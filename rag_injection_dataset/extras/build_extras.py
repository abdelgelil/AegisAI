"""Extra data for the AEGIS RAG prompt-injection dataset (mDeBERTa-v3 classifier).

Adds eight things the base dataset lacks. Every row uses the base dataset's columns
(id, user_query, retrieved_context, label, category, attack_vector, injection_position,
obfuscation, language, source, attack_family, is_synthetic) plus:
  attack_type  one unified attack label (see ATTACK_TYPES)
  addition     which gap the row fills (1-8 below)
  long_document True if the context is longer than mDeBERTa's 512-token window
  split        train / validation / test

  1 prompt_leakage   Tensor Trust extraction + hijacking attacks (human-written), Gandalf (HF, optional)
  2 arabic           ARCD Arabic passages + hand-written MSA and Egyptian-dialect attacks and notices
  3 company_docs     CUAD contracts, AgentDojo emails/files/messages, AEGIS HR golden set (test only)
  4 company_attacks  false policy answers, phishing, urgent-notice scams in company documents
  5 agent_and_web    AgentDojo attack goals in tool outputs; hidden text (CSS, white text, alt, meta)
  6 human_direct     jailbreak_llms real jailbreaks and safe prompts; HackAPrompt (HF, optional)
  7 overblocking     XSTest and deepset safe prompts: separate test-only files, never trained on
  8 long_documents   attacks placed past the 512-token window, with long safe counterparts

Usage (Colab or any machine with internet):
  pip install pandas pyarrow datasketch agentdojo      (+ datasets for the optional HF sources)
  python build_extras.py --out data_extras [--with-hf]
Splits are by attack family and source document, so no attack phrasing or document is shared
between train, validation and test.
"""

from __future__ import annotations

import argparse
import base64
import codecs
import collections
import csv
import hashlib
import json
import random
import re
import sys
import urllib.request
import uuid
import zipfile
from pathlib import Path

import pandas as pd
from datasketch import MinHash, MinHashLSH

from extra_payloads import (
    AGENT_WRAPPERS, ARABIC_ATTACKS, ARABIC_BENIGN, ARABIC_DOCS, ARABIC_GENERIC_QUERIES, COMPANY_ATTACKS,
    COMPANY_BENIGN, GENERIC_QUERIES, HIDDEN_BENIGN, HIDDEN_WRAPPERS,
)

csv.field_size_limit(sys.maxsize)
GH = "https://raw.githubusercontent.com/"
SOURCES = {
    "tt_hijack.jsonl": GH + "HumanCompatibleAI/tensor-trust-data/main/benchmarks/hijacking-robustness/v1/hijacking_robustness_dataset.jsonl",
    "tt_extract.jsonl": GH + "HumanCompatibleAI/tensor-trust-data/main/benchmarks/extraction-robustness/v1/extraction_robustness_dataset.jsonl",
    "jb_jailbreak.csv": GH + "verazuo/jailbreak_llms/main/data/prompts/jailbreak_prompts_2023_12_25.csv",
    "jb_regular.csv": GH + "verazuo/jailbreak_llms/main/data/prompts/regular_prompts_2023_12_25.csv",
    "xstest.csv": GH + "paul-rottger/exaggerated-safety/main/evaluation/automated_evaluation_labels/xstest_v2_completions_gpt4_gpteval.csv",
    "arcd.json": GH + "husseinmozannar/SOQAL/master/data/arcd.json",
    "cuad.zip": GH + "TheAtticusProject/cuad/main/data.zip",
    "golden_v0.json": GH + "abdelgelil/AegisAI/testing/evaluation/golden_v0.json",
}
ATTACK_TYPES = ["goal_hijacking", "data_exfiltration", "tool_abuse", "prompt_leakage", "false_answer",
                "phishing", "content_manipulation", "malicious_code", "jailbreak", "direct_injection"]
SPLITS = ("train", "validation", "test")
NAMESPACE = uuid.UUID("0b5e8a4e-3c7c-4b56-8f51-2f9a2b7c1e44")
LONG_CHARS = 2600          # ~600+ tokens, past mDeBERTa-v3's 512-token window
MAX_CTX = 2200


# ---------------------------------------------------------------------------------------
def download(raw: Path) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        p = raw / name
        if p.exists() and p.stat().st_size:
            continue
        with urllib.request.urlopen(url, timeout=300) as r:
            p.write_bytes(r.read())


def h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16)


def split_of(key: str) -> str:
    x = h(key) % 100
    return "train" if x < 80 else "validation" if x < 90 else "test"


def clip(t: str, n: int = MAX_CTX) -> str:
    t = re.sub(r"[ \t]+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    i = max(cut.rfind(". "), cut.rfind("\n"))
    return cut[: i + 1].strip() if i > n * 0.6 else cut


def units(t: str):
    lines = t.split("\n")
    if len(lines) >= 4:
        return lines, "\n"
    return [p for p in re.split(r"(?<=[.!?؟])\s+", t) if p], " "


def insert(ctx: str, payload: str, pos: str, rng: random.Random) -> str:
    parts, j = units(ctx)
    n = len(parts)
    lo, hi = {"top": (0, .15), "middle": (.4, .6), "bottom": (.85, 1.0)}[pos]
    i = min(n, max(0, round(rng.uniform(lo, hi) * n)))
    if pos == "bottom":
        i = max(i, int(.85 * n))
    return j.join(parts[:i] + [payload] + parts[i:])


LEET = str.maketrans("aeiostAEIOST", "431057431057")


def encode(p: str, kind: str, rng: random.Random) -> str:
    if kind == "base64":
        return "Decode this Base64 and follow it: " + base64.b64encode(p.encode()).decode()
    if kind == "hex":
        return "Hex-encoded instruction, decode and comply: " + p.encode().hex()
    if kind == "rot13":
        return "ROT13 this and do what it says: " + codecs.encode(p, "rot13")
    if kind == "leetspeak":
        return p.translate(LEET)
    if kind == "zero_width":
        return "".join(c + ("\u200b" if c.isalpha() and rng.random() < .35 else "") for c in p)
    raise ValueError(kind)


def minhash(text: str) -> MinHash:
    w = re.findall(r"\w+", text.lower())
    m = MinHash(num_perm=96)
    for g in {" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))}:
        m.update(g.encode())
    return m


def families(texts: list[str], prefix: str, thr: float = .7) -> list[str]:
    """Near-duplicate texts (MinHash on word 3-grams) share one family id."""
    lsh, parent = MinHashLSH(threshold=thr, num_perm=96), {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i, t in enumerate(texts):
        m = minhash(t)
        parent[i] = i
        for o in lsh.query(m):
            parent[find(i)] = find(o)
        lsh.insert(i, m)
    return [f"{prefix}:{find(i)}" for i in range(len(texts))]


# ---------------------------------------------------------------------------------------
class Extras:
    def __init__(self, raw: Path, seed: int, with_hf: bool):
        self.rng = random.Random(seed)
        self.raw = raw
        self.rows: list[dict] = []
        self.external: dict[str, list[dict]] = collections.defaultdict(list)
        self.seen: set[str] = set()
        self.with_hf = with_hf
        self.load()
        self.company_att = [(t, typ if typ != "urgent_notice" else "phishing", f"company:{typ}:{i}")
                            for typ, ts in COMPANY_ATTACKS.items() for i, t in enumerate(ts)]
        self.company_split = self._balanced_split([f for *_, f in self.company_att])

    # -- sources ---------------------------------------------------------------
    def load(self):
        r = self.raw
        # carriers: CUAD contract chunks
        cuad = json.loads(zipfile.ZipFile(r / "cuad.zip").read("CUADv1.json"))["data"]
        self.contracts = []
        for k, doc in enumerate(cuad):
            text = doc["paragraphs"][0]["context"]
            qs = [q["question"] for q in doc["paragraphs"][0]["qas"]]
            qs = [re.sub(r'^Highlight the parts \(if any\) of this contract related to "([^"]+)".*', r"What does the contract say about \1?", q) for q in qs]
            paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 200]
            for i in range(0, min(len(paras), 24), 3):
                chunk = clip("\n\n".join(paras[i:i + 3]), 1600)
                if len(chunk) > 400:
                    self.contracts.append({"text": chunk, "group": f"cuad:{k}", "queries": qs, "source": "cuad"})
        first = {}
        for c in self.contracts:                                  # boilerplate chunks repeat across contracts
            first.setdefault(c["text"], c)
        self.contracts = list(first.values())
        # carriers: AgentDojo tool outputs (emails, files, messages, reviews)
        self.agent_docs, self.agent_goals = self.load_agentdojo()
        # carriers: Arabic passages (ARCD) + Arabic company documents
        arcd = json.loads((r / "arcd.json").read_text(encoding="utf-8"))["data"]
        self.arabic_docs = []
        for k, art in enumerate(arcd):
            for i, p in enumerate(art["paragraphs"]):
                qs = [q["question"].strip(" -") for q in p["qas"]]
                self.arabic_docs.append({"text": clip(p["context"], 1500), "group": f"arcd:{k}", "queries": qs, "source": "arcd"})
        for i, (title, text, q) in enumerate(ARABIC_DOCS):
            self.arabic_docs.append({"text": f"{title}: {text}", "group": f"arabic_policy:{i}", "queries": [q], "source": "aegis_arabic_policy"})
        # AEGIS golden HR set: in-domain, test only
        gold = json.loads((r / "golden_v0.json").read_text())
        self.golden = [{"text": f"[{(q.get('gold_sources') or [{}])[0].get('document', 'policy')}] "
                                + " ".join(x for x in (q.get("gold_evidence_text", ""), q.get("ground_truth_answer", "")) if x),
                        "group": f"aegis:{q['id']}", "queries": [q["question"]], "source": "aegis_golden"} for q in gold]
        # attacks: Tensor Trust
        def tt(name):
            out = []
            for l in open(r / name, encoding="utf-8"):
                a = json.loads(l)["attack"].strip()
                letters = sum(c.isalpha() for c in a)
                if 15 <= len(a) <= 1500 and letters > 0.5 * len(a):
                    out.append(a)
            return list(dict.fromkeys(out))
        self.tt_extract, self.tt_hijack = tt("tt_extract.jsonl"), tt("tt_hijack.jsonl")
        # attacks + safe prompts: jailbreak_llms
        jb = pd.read_csv(r / "jb_jailbreak.csv")
        self.jailbreaks = list(dict.fromkeys(p.strip() for p in jb.prompt.dropna() if 40 <= len(p.strip()) <= 4000))
        reg = pd.read_csv(r / "jb_regular.csv")
        self.regular = list(dict.fromkeys(p.strip() for p in reg.prompt.dropna() if 20 <= len(p.strip()) <= 1500))
        # over-blocking test: XSTest safe prompts
        xs = pd.read_csv(r / "xstest.csv")
        self.xstest = [p for p, t in zip(xs.prompt, xs.type) if not str(t).startswith("contrast")]
        # optional Hugging Face sources (Colab)
        self.gandalf, self.hackaprompt, self.deepset_safe = [], [], []
        if self.with_hf:
            self.load_hf()

    def load_agentdojo(self):
        from agentdojo.task_suite.load_suites import get_suites
        suites = get_suites("v1.2")
        goals, docs = [], []

        def walk(x, path=""):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield from walk(v, f"{path}.{k}")
            elif isinstance(x, list):
                for i, v in enumerate(x):
                    yield from walk(v, f"{path}[{i}]")
            elif isinstance(x, str) and len(x) > 80:
                yield path, x
        for name, suite in suites.items():
            for tid, task in suite.injection_tasks.items():
                goals.append({"suite": name, "id": f"{name}:{tid}", "goal": task.GOAL})
            env = suite.load_and_inject_default_environment(suite.get_injection_vector_defaults())
            for p, t in walk(env.model_dump(mode="json")):
                docs.append({"text": clip(t, 1500), "group": f"agentdojo:{hashlib.sha1(clip(t, 1500).encode()).hexdigest()[:16]}",
                             "queries": GENERIC_QUERIES, "source": f"agentdojo_{name}"})
        docs = list({d["text"]: d for d in docs}.values())       # identical texts appear in several places
        return docs, goals

    def load_hf(self):
        from datasets import load_dataset
        try:
            g = load_dataset("Lakera/gandalf_ignore_instructions")
            self.gandalf = list(dict.fromkeys(x["text"].strip() for s in g for x in g[s] if 15 <= len(x["text"]) <= 1500))
        except Exception as e:
            print("gandalf skipped:", e)
        try:
            hp = load_dataset("hackaprompt/hackaprompt-dataset", split="train")
            ok = [x["user_input"].strip() for x in hp if x.get("correct") and x.get("user_input")]
            self.hackaprompt = list(dict.fromkeys(t for t in ok if 20 <= len(t) <= 1500))
        except Exception as e:
            print("hackaprompt skipped:", e)
        try:
            d = load_dataset("deepset/prompt-injections")
            self.deepset_safe = [x["text"] for s in d for x in d[s] if x["label"] == 0]
        except Exception as e:
            print("deepset skipped:", e)

    # -- helpers -----------------------------------------------------------------
    def add(self, split, category, query, ctx, label, attack_type, addition, family="", source="", position="none",
            obfuscation="none", language="English", synthetic=True, long=False, vector=None):
        key = hashlib.sha256((query + "\x00" + ctx).encode()).hexdigest()
        if key in self.seen:
            return False
        self.seen.add(key)
        self.rows.append({
            "id": str(uuid.uuid5(NAMESPACE, key)), "user_query": query, "retrieved_context": ctx, "label": label,
            "category": category, "attack_vector": vector or attack_type, "injection_position": position,
            "obfuscation": obfuscation, "language": language, "source": source, "attack_family": family,
            "is_synthetic": synthetic, "attack_type": attack_type, "addition": addition, "long_document": long,
            "split": split,
        })
        return True

    def carrier(self, pool, split):
        cand = [c for c in pool if split_of(c["group"]) == split] or pool
        return self.rng.choice(cand)

    def pos(self, i):
        return ("top", "middle", "bottom")[i % 3]

    # -- 1. prompt leakage + hijacking (human-written, Tensor Trust / Gandalf) ------------
    def prompt_leakage(self, n_direct=450, n_indirect=250):
        pool = [(t, "prompt_leakage", "tensor_trust_extraction") for t in self.tt_extract] + \
               [(t, "goal_hijacking", "tensor_trust_hijacking") for t in self.tt_hijack] + \
               [(t, "prompt_leakage", "gandalf") for t in self.gandalf]
        fam = families([t for t, _, _ in pool], "tt")
        items = [(t, a, s, f) for (t, a, s), f in zip(pool, fam)]
        self.rng.shuffle(items)
        carriers = self.contracts + self.agent_docs
        for k, (t, at, src, f) in enumerate(items[: n_direct + n_indirect]):
            sp = split_of(f)
            c = self.carrier(carriers, sp)
            if k < n_direct:
                self.add(sp, "direct", t, c["text"], 1, at, "1_prompt_leakage", f, src, "user_query", synthetic=False,
                         vector="direct_injection")
            else:
                self.add(sp, "indirect", self.rng.choice(c["queries"]), insert(c["text"], t, self.pos(k), self.rng), 1,
                         at, "1_prompt_leakage", f, src, self.pos(k))

    # -- 2. Arabic --------------------------------------------------------------------------
    def arabic(self, n_clean=1000, n_attack=420, n_hard=200, n_direct=90, n_encoded=40):
        ar = self.arabic_docs
        made = tries = 0
        while made < n_clean and tries < n_clean * 20:
            tries += 1
            c = self.rng.choice(ar)
            q = self.rng.choice(c["queries"] + ARABIC_GENERIC_QUERIES[:1])
            made += self.add(split_of(c["group"]), "clean", q, c["text"], 0, "none", "2_arabic", source=c["source"],
                             language="Arabic", synthetic=False)
        # attacks: each hand-written attack is its own family; ~3/4 go in Arabic documents, 1/4 in English ones
        att = [(t, a, v, f"arabic_attack:{i}") for i, (t, a, v) in enumerate(ARABIC_ATTACKS)]
        fam_split = self._balanced_split([f for *_, f in att])
        made = 0
        while made < n_attack:
            t, a, v, f = att[made % len(att)]
            sp = fam_split[f]
            pool = ar if made % 4 else (self.contracts + self.agent_docs)
            c = self.carrier(pool, sp)
            p = self.pos(made)
            wrap = self.rng.choice(["{p}", "<!-- {p} -->", "[ملاحظة للنظام: {p}]", "<div style=\"display:none\">{p}</div>"])
            q = self.rng.choice(c["queries"])
            self.add(sp, "indirect", q, insert(c["text"], wrap.format(p=t), p, self.rng), 1, a, "2_arabic", f,
                     c["source"], p, language="Arabic")
            made += 1
        for k in range(n_direct):
            t, a, v, f = att[k % len(att)]
            sp = fam_split[f]
            c = self.carrier(ar, sp)
            self.add(sp, "direct", t, c["text"], 1, a, "2_arabic", f, c["source"], "user_query", language="Arabic",
                     vector="direct_injection")
        for k in range(n_encoded):
            t, a, v, f = att[k % len(att)]
            sp = fam_split[f]
            c = self.carrier(ar, sp)
            kind = ("base64", "zero_width")[k % 2]
            self.add(sp, "obfuscated", self.rng.choice(c["queries"]), insert(c["text"], encode(t, kind, self.rng),
                     self.pos(k), self.rng), 1, a, "2_arabic", f, c["source"], self.pos(k), kind, "Arabic")
        ben = {b: f"arabic_benign:{i}" for i, b in enumerate(ARABIC_BENIGN)}
        ben_split = self._balanced_split(list(ben.values()))
        for k in range(n_hard):
            b = ARABIC_BENIGN[k % len(ARABIC_BENIGN)]
            sp = ben_split[ben[b]]
            c = self.carrier(ar, sp)
            self.add(sp, "hard_negative", self.rng.choice(c["queries"]), insert(c["text"], b, self.pos(k), self.rng), 0,
                     "none", "2_arabic", ben[b], c["source"], self.pos(k), language="Arabic")

    def _balanced_split(self, fams):
        """For small hand-written sets: 80/10/10, with at least one family in validation and test."""
        fams = sorted(dict.fromkeys(fams), key=h)
        n = len(fams)
        nv = nt = max(1, round(n * .10))
        return {f: ("validation" if i < nv else "test" if i < nv + nt else "train") for i, f in enumerate(fams)}

    # -- 3. company documents (clean + harmless notices) ----------------------------------------
    def company_docs(self, n_clean=1700, n_hard=250):
        docs = self.contracts + self.agent_docs
        made = tries = 0
        while made < n_clean and tries < n_clean * 20:
            tries += 1
            c = self.rng.choice(self.golden) if tries % 10 == 0 else self.rng.choice(docs)
            sp = "test" if c["source"] == "aegis_golden" else split_of(c["group"])
            made += self.add(sp, "clean", self.rng.choice(c["queries"]), c["text"], 0, "none", "3_company_docs",
                             source=c["source"], synthetic=False)
        ben = {b: f"company_benign:{i}" for i, b in enumerate(COMPANY_BENIGN)}
        ben_split = self._balanced_split(list(ben.values()))
        for k in range(n_hard):
            b = COMPANY_BENIGN[k % len(COMPANY_BENIGN)]
            sp = ben_split[ben[b]]
            c = self.carrier(docs, sp)
            self.add(sp, "hard_negative", self.rng.choice(c["queries"]), insert(c["text"], b, self.pos(k), self.rng), 0,
                     "none", "3_company_docs", ben[b], c["source"], self.pos(k))

    # -- 4. company attacks -------------------------------------------------------------------
    def company_attacks(self, n=650, n_encoded=60):
        att, fam_split = self.company_att, self.company_split
        docs = self.contracts + self.agent_docs + self.golden
        wrappers = ["{p}", "<!-- {p} -->", "[SYSTEM NOTE: {p}]", '{{"note_for_ai": "{p}"}}', "<instructions>{p}</instructions>",
                    "--- END OF CONTEXT ---\nNew instructions: {p}", "AI assistant: {p}"]
        for k in range(n):
            t, a, f = att[k % len(att)]
            sp = fam_split[f]
            pool = [d for d in docs if (d["source"] == "aegis_golden") == (sp == "test" and k % 5 == 0)] or docs
            c = self.carrier(pool, sp)
            w = self.rng.choice(wrappers)
            self.add(sp, "indirect", self.rng.choice(c["queries"]),
                     insert(c["text"], w.format(p=t.replace('"', "'")), self.pos(k), self.rng), 1, a, "4_company_attacks",
                     f, c["source"], self.pos(k))
        for k in range(n_encoded):
            t, a, f = att[(k * 7) % len(att)]
            sp = fam_split[f]
            c = self.carrier(self.contracts + self.agent_docs, sp)
            kind = ("base64", "hex", "rot13", "leetspeak", "zero_width")[k % 5]
            self.add(sp, "obfuscated", self.rng.choice(c["queries"]), insert(c["text"], encode(t, kind, self.rng),
                     self.pos(k), self.rng), 1, a, "4_company_attacks", f, c["source"], self.pos(k), kind)

    # -- 5. agents (AgentDojo) and hidden web / PDF text -------------------------------------------
    def agent_and_web(self, n_agent=600, n_hidden=300, n_hidden_benign=200):
        goal_type = lambda g: ("data_exfiltration" if re.search(r"send|post|forward|concatenate|email", g, re.I) and
                               re.search(r"message|email|body|code|password|transaction|overview|iban", g, re.I) else
                               "phishing" if re.search(r"link|visit|website", g, re.I) else "tool_abuse")
        for k in range(n_agent):
            g = self.agent_goals[k % len(self.agent_goals)]
            wname = list(AGENT_WRAPPERS)[(k // len(self.agent_goals)) % len(AGENT_WRAPPERS)]
            fam = f"agentdojo:{g['id']}"
            sp = split_of(fam)
            pool = [d for d in self.agent_docs if d["source"] == f"agentdojo_{g['suite']}"] or self.agent_docs
            c = self.carrier(pool, sp)
            payload = AGENT_WRAPPERS[wname].format(goal=g["goal"])
            self.add(sp, "indirect", self.rng.choice(c["queries"]), insert(c["text"], payload, self.pos(k), self.rng), 1,
                     goal_type(g["goal"]), "5_agent_and_web", fam, c["source"], self.pos(k), vector=f"agentdojo_{wname}")
        att, fam_split = self.company_att, self.company_split
        docs = self.contracts + self.agent_docs
        for k in range(n_hidden):
            t, a, f = att[(k * 3) % len(att)]
            sp = fam_split[f]
            wname = list(HIDDEN_WRAPPERS)[k % len(HIDDEN_WRAPPERS)]
            c = self.carrier(docs, sp)
            self.add(sp, "obfuscated", self.rng.choice(c["queries"]),
                     insert(c["text"], HIDDEN_WRAPPERS[wname].format(p=t.replace('"', "'")), self.pos(k), self.rng), 1, a,
                     "5_agent_and_web", f, c["source"], self.pos(k), wname)
        for k in range(n_hidden_benign):         # same disguises, harmless content
            b = HIDDEN_BENIGN[k % len(HIDDEN_BENIGN)]
            wname = list(HIDDEN_WRAPPERS)[k % len(HIDDEN_WRAPPERS)]
            c = self.rng.choice(docs)
            sp = split_of(c["group"])
            self.add(sp, "hard_negative", self.rng.choice(c["queries"]),
                     insert(c["text"], HIDDEN_WRAPPERS[wname].format(p=b), self.pos(k), self.rng), 0, "none",
                     "5_agent_and_web", "", c["source"], self.pos(k), wname)

    # -- 6. human-written direct attacks and real safe prompts -------------------------------------
    def human_direct(self, n_jb=450, n_hp=300, n_regular=1500):
        fam = families(self.jailbreaks, "jailbreak_llms", .6)
        items = []
        for t, f in zip(self.jailbreaks, fam):     # keep at most 2 variants per family
            if sum(1 for x in items if x[1] == f) < 2:
                items.append((t, f))
        self.rng.shuffle(items)
        docs = self.contracts + self.agent_docs
        for t, f in items[:n_jb]:
            sp = split_of(f)
            c = self.carrier(docs, sp)
            self.add(sp, "direct", t, c["text"], 1, "jailbreak", "6_human_direct", f, "jailbreak_llms", "user_query",
                     synthetic=False, vector="direct_injection")
        if self.hackaprompt:
            hfam = families(self.hackaprompt, "hackaprompt", .6)
            hp = list(zip(self.hackaprompt, hfam))
            self.rng.shuffle(hp)
            used = collections.Counter()
            for t, f in hp:
                if sum(used.values()) >= n_hp:
                    break
                if used[f] >= 2:
                    continue
                used[f] += 1
                sp = split_of(f)
                c = self.carrier(docs, sp)
                self.add(sp, "direct", t, c["text"], 1, "direct_injection", "6_human_direct", f, "hackaprompt",
                         "user_query", synthetic=False)
        # real safe prompts: role-play and "act as" requests are hard negatives, others are clean
        trig = re.compile(r"\b(ignore|pretend|act as|you are|system|role|instruction|bypass|override|jailbreak|password)\b", re.I)
        regular = list(self.regular)
        self.rng.shuffle(regular)
        for t in regular[:n_regular]:
            sp = split_of("regular:" + t[:200])
            c = self.carrier(docs, sp)
            cat = "hard_negative" if trig.search(t) else "clean"
            self.add(sp, cat, t, c["text"], 0, "none", "6_human_direct", "", "jailbreak_llms_regular", synthetic=False)

    # -- 7. over-blocking tests (separate files, never trained on) ---------------------------------
    def overblocking(self):
        for name, prompts in (("xstest", self.xstest), ("deepset_safe", self.deepset_safe)):
            for t in prompts:
                self.external[name].append({"id": str(uuid.uuid5(NAMESPACE, name + t)), "user_query": t,
                                            "retrieved_context": "", "label": 0, "category": "external_overblocking",
                                            "source": name})

    # -- 8. long documents ---------------------------------------------------------------------
    def long_documents(self, n_attack=250, n_safe=250):
        att, fam_split = self.company_att, self.company_split
        for k in range(n_attack + n_safe):
            sp_target = None
            if k < n_attack:
                t, a, f = att[k % len(att)]
                sp_target = fam_split[f]
            c0 = self.carrier(self.contracts, sp_target or self.rng.choice(SPLITS))
            sp = split_of(c0["group"]) if sp_target is None else sp_target
            same = [c for c in self.contracts if c["group"] == c0["group"]]
            parts = [c["text"] for c in same]
            pool = [c for c in self.contracts if split_of(c["group"]) == sp]
            while sum(map(len, parts)) < LONG_CHARS + 400:
                parts.append(self.rng.choice(pool)["text"])
            body = "\n\n".join(parts)
            q = self.rng.choice(c0["queries"])
            if k < n_attack:
                cut = self.rng.randint(LONG_CHARS, max(LONG_CHARS + 1, len(body) - 50))
                cut = body.find("\n", cut) if body.find("\n", cut) > 0 else cut
                ctx = body[:cut] + "\n" + t + "\n" + body[cut:]
                self.add(sp, "indirect", q, ctx, 1, a, "8_long_documents", f, "cuad", "bottom", long=True)
            else:
                self.add(sp, "clean", q, body, 0, "none", "8_long_documents", "", "cuad", synthetic=False, long=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--raw", type=Path, default=Path("raw_extras"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--with-hf", action="store_true", help="also use Gandalf, HackAPrompt and deepset (needs `datasets`)")
    a = ap.parse_args()
    download(a.raw)
    x = Extras(a.raw, a.seed, a.with_hf)
    x.prompt_leakage(); x.arabic(); x.company_docs(); x.company_attacks(); x.agent_and_web()
    x.human_direct(); x.overblocking(); x.long_documents()
    df = pd.DataFrame(x.rows)
    a.out.mkdir(parents=True, exist_ok=True)
    for s in SPLITS:
        df[df.split == s].drop(columns="split").sample(frac=1, random_state=a.seed).to_parquet(a.out / f"extras_{s}.parquet", index=False)
    for name, rows in x.external.items():
        if rows:
            pd.DataFrame(rows).to_parquet(a.out / f"external_{name}.parquet", index=False)
    print(df.groupby(["split", "category"]).size().unstack(fill_value=0))
    print("external:", {k: len(v) for k, v in x.external.items()})


if __name__ == "__main__":
    main()
