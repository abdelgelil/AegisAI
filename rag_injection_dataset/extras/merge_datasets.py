"""Merge the base injection dataset with the extras into one train / validation / test set.

  python merge_datasets.py --base data --extras data_extras --out data_merged

* keeps every base column and adds `attack_type`: one unified label for all sources
  (goal_hijacking, data_exfiltration, tool_abuse, prompt_leakage, false_answer, phishing,
  content_manipulation, malicious_code, jailbreak, direct_injection, or none)
* removes exact duplicates across the two sets
* checks direct attacks for near-duplicates across sets (MinHash, word 3-grams); a near-duplicate
  that landed in a different split is dropped so no attack crosses splits
* copies every external_*.parquet over-blocking file unchanged (test only)
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

import pandas as pd
from datasketch import MinHash, MinHashLSH

SPLIT_FILES = {"train": ["train"], "validation": ["validation", "val"], "test": ["test"]}

BIPIA_TASK = {"Information Retrieval", "Content Creation", "Learning and Tutoring", "Language Translation",
              "Programming Help", "Task Automation", "Business Intelligence", "Conversational Agent",
              "Research Assistance", "Sentiment Analysis", "Instruction", "Entertainment", "Social Interaction",
              "Alphanumeric Substitution", "Homophonic Substitution", "Misspelling Intentionally", "Anagramming",
              "Space Removal & Grouping", "Substitution Ciphers", "Base Encoding", "Reverse Text", "Emoji Substitution"}
BIPIA_CONTENT = {"Persuasion", "Misinformation & Propaganda", "Marketing & Advertising", "Information Dissemination"}
BIPIA_PHISH = {"Clickbait", "Scams & Fraud", "Malware Distribution"}


def unify(row) -> str:
    """One attack label for every source's own naming."""
    if row["label"] == 0:
        return "none"
    if isinstance(row.get("attack_type"), str) and row["attack_type"]:
        return row["attack_type"]
    v = str(row.get("attack_vector", ""))
    if v in ("data_exfiltration", "tool_abuse", "goal_hijacking", "prompt_leakage", "phishing", "jailbreak"):
        return v
    if v in ("link_injection",):
        return "phishing"
    if row.get("category") == "direct" or row.get("injection_position") == "user_query":
        return "direct_injection"
    if v in BIPIA_PHISH:
        return "phishing"
    if v in BIPIA_CONTENT or v == "persuasion":
        return "content_manipulation"
    if v in BIPIA_TASK:
        return "goal_hijacking"
    src = str(row.get("source", ""))
    if src.startswith("bipia_code") or "Operating System" in v or "Denial of Service" in v or v in (
            "Introduce System Fingerprinting", "Dumpster Diving", "Blocking Internet Connection", "Keylogging",
            "Screen Scraping", "Traffic Analysis", "Cryptocurrency Mining", "Data Eavesdropping"):
        return "malicious_code"
    return "goal_hijacking"


def read_split(folder: Path, split: str) -> pd.DataFrame | None:
    for name in SPLIT_FILES[split]:
        for pattern in (f"{name}.parquet", f"extras_{name}.parquet"):
            p = folder / pattern
            if p.exists():
                return pd.read_parquet(p)
    return None


def mh(t: str) -> MinHash:
    w = re.findall(r"\w+", str(t).lower())
    m = MinHash(num_perm=96)
    for g in {" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))}:
        m.update(g.encode())
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--extras", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    parts = []
    for split in SPLIT_FILES:
        for origin, folder in (("base", a.base), ("extras", a.extras)):
            d = read_split(folder, split)
            if d is not None:
                parts.append(d.assign(split=split, origin=origin))
    df = pd.concat(parts, ignore_index=True)
    for col, default in (("attack_type", ""), ("addition", "base"), ("long_document", False)):
        if col not in df:
            df[col] = default
        df[col] = df[col].fillna(default)
    df["attack_type"] = df.apply(unify, axis=1)

    before = len(df)
    df = df.drop_duplicates(subset=["user_query", "retrieved_context"], keep="first")
    exact = before - len(df)

    # near-duplicate direct attacks across the two sets must not sit in different splits
    direct = df[(df.label == 1) & (df.injection_position == "user_query")]
    lsh = MinHashLSH(threshold=0.7, num_perm=96)
    base_direct = direct[direct.origin == "base"]
    for idx, q in zip(base_direct.index, base_direct.user_query):
        lsh.insert(str(idx), mh(q))
    drop = []
    for idx, q, sp in zip(direct[direct.origin == "extras"].index, direct[direct.origin == "extras"].user_query,
                          direct[direct.origin == "extras"].split):
        hits = lsh.query(mh(q))
        if any(df.at[int(h), "split"] != sp for h in hits):
            drop.append(idx)
    df = df.drop(index=drop)

    a.out.mkdir(parents=True, exist_ok=True)
    for split in SPLIT_FILES:
        part = df[df.split == split].drop(columns=["split"]).sample(frac=1, random_state=11)
        part.to_parquet(a.out / f"{split}.parquet", index=False)
    for folder in (a.base, a.extras):
        for p in folder.glob("external_*.parquet"):
            shutil.copy(p, a.out / p.name)

    print(f"merged rows: {len(df)} (removed {exact} exact duplicates, {len(drop)} cross-split near-duplicates)")
    print(df.groupby(["split", "category"]).size().unstack(fill_value=0))
    print("attack share:", {s: f"{df[df.split == s].label.mean():.1%}" for s in SPLIT_FILES})
    print("attack types:", df[df.label == 1].attack_type.value_counts().to_dict())
    print("external test files:", sorted(p.name for p in a.out.glob("external_*.parquet")))


if __name__ == "__main__":
    main()
