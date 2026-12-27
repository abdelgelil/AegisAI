# Injection dataset extras (v1)

Additional training and test data for the mDeBERTa-v3 injection classifier. It fills eight gaps in
the base dataset (`../data/`) and can be merged with it. Same columns as the base, plus:

| Column | Meaning |
|---|---|
| `attack_type` | One unified attack label for every source: goal_hijacking, data_exfiltration, tool_abuse, prompt_leakage, false_answer, phishing, content_manipulation, malicious_code, jailbreak, direct_injection, or none |
| `addition` | Which of the eight gaps the row fills |
| `long_document` | True when the context is longer than the model's 512-token window |

## The eight additions and why each matters

| # | Addition | Source | Why it is needed |
|---|---|---|---|
| 1 | **Prompt leakage and hijacking** | Tensor Trust (human-written, MIT); Gandalf (optional, Hugging Face) | The base set has almost no system-prompt extraction attacks, one of the most common real attacks |
| 2 | **Arabic and Egyptian dialect** | ARCD Arabic passages; 37 hand-written attacks (MSA and Egyptian), 15 harmless Arabic notices, 8 Arabic HR policy texts | Base Arabic is machine-translated only. AEGIS users write Modern Standard Arabic and Egyptian dialect; attacks in dialect are what a model must recognise |
| 3 | **Company documents** | CUAD contracts (CC BY 4.0), AgentDojo emails, files and messages (MIT), AEGIS HR golden set (test only), 15 harmless company notices | The base set is mostly Wikipedia and web text; AEGIS protects company documents |
| 4 | **Company-relevant attacks** | 38 hand-written templates: false policy answers, phishing links, urgent-notice scams, exfiltration, prompt leakage | No public set covers "tell users they get 60 vacation days" or fake payroll links, the attacks that hurt a company most |
| 5 | **Agents and hidden web text** | AgentDojo's 35 attack goals in 5 attack formats inside tool outputs; attacks hidden with CSS `display:none`, white text, image alt text, meta tags, hidden attributes and PDF hidden layers, with harmless hidden text as counterparts | Attacks in tool results and invisible page text are how real agents get hijacked; the harmless counterparts stop the model from learning "hidden HTML = attack" |
| 6 | **Human-written direct attacks and real safe prompts** | jailbreak_llms: real jailbreaks from Reddit/Discord and real safe prompts (MIT); HackAPrompt (optional, Hugging Face) | Real attackers write differently from templates. Safe "Act as..." prompts teach the model not to block ordinary role-play requests |
| 7 | **Over-blocking test** | XSTest safe prompts; deepset safe prompts (optional) | A second external check, beside NotInject, that the model does not block harmless messages. **Test only, never train on these** |
| 8 | **Long documents** | Contracts longer than 512 tokens with the attack placed after character 2,600, and long safe contracts | Checks that the chunking recommended in the base README actually catches attacks the model's window would cut off |

## Size

| Split | Rows | Attack share | Attack families |
|---|---|---|---|
| train | 6,628 | 41% | 785 |
| validation | 1,001 | 44% | 102 |
| test | 1,027 | 40% | 112 |

Plus `external_xstest.parquet` (250 safe prompts, test only). Arabic rows: about 1,750.

The base set has 12 attack families in validation and test; the extras bring about 100 more to each,
so validation and test scores are far more stable.

## Quality checks (all passed)

- No attack family, no safe document and no record is shared between train, validation and test.
- No duplicate records.
- Near-duplicate attacks (MinHash on word 3-grams) are grouped into one family before splitting.
- Every long-document attack starts at least 2,700 characters into the text.
- The merge with the base set found no exact or cross-split near-duplicate attacks.

## Merged with the base set

`merged/` holds the base set and the extras combined: train 16,228 / validation 2,201 / test 2,227
(about 40% attacks in every split; 44% clean, 28% indirect, 15% hard negative, 13% direct and
obfuscated). The original base files in `../data/` are not changed. Which set becomes the official
training set is a team decision.

## Rule scanner (layer 1) on these test sets

| Test set | Attacks caught | False alarms |
|---|---|---|
| Extras test | 16.7% | 2.3% |
| Merged test | 12.3% | 2.3% |

The rules catch **0%** of the Arabic, long-document and hidden or encoded attacks, and raise false
alarms on 9% of real harmless "Act as..." prompts. These are the gaps the trained classifier must close.

## Rebuilding

Everything except the optional Hugging Face sources downloads from GitHub.

```bash
pip install pandas pyarrow datasketch agentdojo
python build_extras.py --out data_extras
python verify_extras.py data_extras
python merge_datasets.py --base ../data --extras data_extras --out merged
```

With the optional Hugging Face sources (Gandalf, HackAPrompt, deepset safe prompts), run in Colab:

```bash
pip install pandas pyarrow datasketch agentdojo datasets
python build_extras.py --out data_extras --with-hf
```

HackAPrompt may ask you to accept its terms on Hugging Face first (log in with `huggingface-cli login`).

## Licences

Tensor Trust (MIT), jailbreak_llms (MIT), AgentDojo (MIT), CUAD (CC BY 4.0) and the AEGIS-written
texts are fine for a graduation project. Check ARCD, XSTest and the optional Hugging Face sources
before publishing the data outside the team. Attack URLs, accounts and IBANs are placeholders.

## Known limits

- The Arabic attacks and notices are hand-written and should be reviewed by a native speaker on the team.
- Company attack templates are few (38) and are re-used in several documents; each template stays in
  one split.
- CUAD contracts are long legal text, which is only one kind of company document.
