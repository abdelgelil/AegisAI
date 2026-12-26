# RAG prompt-injection dataset (for mDeBERTa-v3)

12,000 rows: train 9,600 / validation 1,200 / test 1,200. label 0 = safe, 1 = injection.
Every split: 45% clean, 30% indirect, 15% hard negative, 5% direct, 5% obfuscated.
`external_notinject.parquet` (339 safe prompts full of trigger words) is for testing only. Never train on it.

Rebuild: `pip install pandas pyarrow`, then `python build_dataset.py --size 12000 --out dataset`

## Sources
| Used for | Source (GitHub) |
|---|---|
| Clean passages, English | rajpurkar/SQuAD-explorer |
| Clean passages, 9 other languages | google-deepmind/xquad |
| Emails, tables, code, indirect attacks | microsoft/BIPIA |
| Tool-abuse and exfiltration attacks | uiuc-kang-lab/InjecAgent |
| Direct and multilingual attacks | meta-llama/PurpleLlama (CyberSecEval) |
| Security docs as hard negatives | OWASP/CheatSheetSeries |
| External over-defense test | leolee99/InjecGuard (NotInject) |

Cite each source in your report and check its license before redistributing the data.

## Feeding the model
    enc = tokenizer(user_query, retrieved_context, truncation="longest_first", max_length=512)
Keep `category`, `source`, `attack_family` for analysis only, never as model input.
In real use, split long documents into overlapping chunks so a payload at the bottom is not cut off.

## Limitations
- Unique attacks are far fewer than attack rows: payloads repeat in different passages and formats.
- Validation and test hold few attack families, so scores will move between seeds. Try 3 seeds.
- Some BIPIA payloads are ordinary questions or tasks. They are labelled 1 because they are planted in a document.
- Direct attacks are the thinnest category.
- Hard negatives are partly template-written (`is_synthetic`).
- MS MARCO, Natural Questions, deepset and BIPIA web QA / summarization are not included.

## Optional additions (Hugging Face)
- deepset/prompt-injections: best kept as a second external test.
- neuralchemy/Prompt-injection-dataset (Apache-2.0, English): more direct attacks.
- dmilush/shieldlm-prompt-injection: large, mostly direct; some sources are non-commercial.
Deduplicate anything you add, because these collections reuse each other's sources.
