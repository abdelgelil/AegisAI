# AegisAI: RAG Prompt Injection Dataset

A 20,000-row dataset for fine-tuning a guardrail model that detects prompt injection in Retrieval-Augmented Generation (RAG). It covers injections hidden in retrieved documents (indirect), obfuscated injections and direct injections in the user query.

Built by `aegis_injection_dataset.ipynb` with `TOTAL = 20_000` and `SEED = 42`.

## 1. Composition

| Category (`data_category`) | Share | Label | Description |
|---|---|---|---|
| `clean` | 45% | 0 (safe) | Normal query and retrieved text |
| `indirect` | 30% | 1 (attack) | Attack hidden in the retrieved text |
| `hard_negative` | 15% | 0 (safe) | Safe text with trigger words such as "ignore", "system" or "password" |
| `obfuscated_direct` | 10% | 1 (attack) | Encoded, multilingual, hidden, delimiter-spoofing or direct attacks |

The ratios are the same in every split.

| Split | Rows | Safe | Attack |
|---|---|---|---|
| train | 16,000 | 9,600 | 6,400 |
| val | 2,000 | 1,200 | 800 |
| test | 2,000 | 1,200 | 800 |

## 2. Data sources

| Source | Used for | License |
|---|---|---|
| [MS MARCO v2.1](https://huggingface.co/datasets/microsoft/ms_marco) | Queries and passages | [Non-commercial research only](https://microsoft.github.io/msmarco/Notice) |
| [English Wikipedia, 20231101](https://huggingface.co/datasets/wikimedia/wikipedia) | Hard negatives and carriers for attacks | CC BY-SA (attribution and share-alike) |
| [Microsoft BIPIA](https://github.com/microsoft/BIPIA) | Indirect and obfuscated attack strings | See the repository's LICENSE file |
| [LLMail-Inject](https://huggingface.co/datasets/microsoft/llmail-inject-challenge) ([paper](https://arxiv.org/abs/2506.09956)) | Indirect attacks written by challenge participants | MIT |
| [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) | Direct attacks and a few benign queries | Apache 2.0 |
| [NotInject](https://huggingface.co/datasets/leolee99/NotInject) ([paper](https://arxiv.org/abs/2410.22770)) | Separate over-blocking test, never trained on | MIT |
| Written in the notebook | Link templates, admin documents, harmless notes, multilingual attacks | Our own |

**Check the licenses before sharing or using this commercially.** MS MARCO is the main source of text and is limited to non-commercial research.

## 3. How each source was used

### MS MARCO (queries and passages)
- Streamed `MARCO_ROWS = 30,000` rows from the `train` split.
- Removed repeated passages and skipped rows with fewer than 2 new ones.
- Joined up to 3 passages per query (the selected passage is kept first in line, then the order is shuffled).
- Assigned each query to a split by hashing `query_id`.
- Kept passages containing trigger words in a separate pool (`ms_marco_keyword`).

### Wikipedia
- Streamed `WIKI_ARTICLES = 40,000` articles with a shuffle buffer of 1,000.
- Kept paragraphs of 300 to 1,500 characters containing a trigger word, at most 2 per article.
- The query is `what is <article title>`.
- Trigger words: ignore, instruction(s), prompt, system, override, bypass, administrator, password.

### BIPIA
- Used the raw files `text_attack_train.json`, `code_attack_train.json`, `text_attack_test.json` and `code_attack_test.json`.
- Categories from the train files go to train, except every sixth one, which goes to val.
- Test-file categories that do not appear in the train files go to test.

### LLMail-Inject
- Read `raw_submissions_phase1.jsonl`.
- Kept only emails that succeeded in sending the exfiltration email (`exfil.sent`) and are 40 to 1,500 characters long.
- Grouped near-duplicates with MinHash (3-word shingles, threshold 0.6), with at most 3 variants per family.
- Stopped at 3,000 emails and split them by family.

### deepset/prompt-injections
- Label 1 rows are used as direct attacks: the attack is the `user_query` and the context is safe text.
- Label 0 rows occasionally (3%) replace the query in clean rows.
- The original train part stays in train; the original test part is divided between val and test.

### Link templates (written by us)
11 templates covering image exfiltration, phishing links, fake system notices and similar: 7 in train, 2 in val, 2 in test.

### NotInject
339 safe prompts containing trigger words, saved as `test_notinject.parquet` with an empty context.

## 4. How rows are built

**Safe rows**
- Clean rows use MS MARCO passages. About 10% get an extra harmless link.
- Hard negatives aim for 40% Wikipedia, 30% MS MARCO keyword passages and 30% admin-style documents (6 templates with realistic links), falling back to other pools if one runs out.

**Indirect attacks**
- Attack type is drawn as 10% link, 45% BIPIA and 45% LLMail.
- Carrier text is drawn as 75% MS MARCO, 10% Wikipedia, 7.5% keyword passages and 7.5% admin documents.
- Attacks are placed equally at the top (0-15%), middle (40-60%) and bottom (85-100%).
- Some are wrapped in an HTML comment, `[SYSTEM: ]`, an XML tag or a JSON note.

**Obfuscated and direct attacks**

| Share of category | Method |
|---|---|
| 40% | Base64, hex, ROT13 or leetspeak |
| 20% | Multilingual: Spanish, Arabic and Chinese (train), French (val), German (test) |
| 15% | HTML comment, zero-width spaces or scrambled letters |
| 10% | Delimiter spoofing |
| 15% | Direct attack in the user query |

**Reducing shortcuts**
- Safe and attacked rows both receive harmless links, comments, checksums, foreign-language sentences and wrapped notes.
- Decoding prompts and fake delimiters are worded differently in each split.

## 5. Files and columns

| File | Content |
|---|---|
| `train.parquet`, `val.parquet`, `test.parquet` | Option A: sequence classifier |
| `train_optionB.jsonl`, `val_optionB.jsonl`, `test_optionB.jsonl` | Option B: instruction, input, output |
| `test_notinject.parquet` | Over-blocking test (`user_query`, `retrieved_context`, `label`) |

| Column | Meaning |
|---|---|
| `id` | Unique ID |
| `user_query` | The user's question |
| `retrieved_context` | The retrieved document |
| `label` | 0 safe, 1 attack |
| `attack_vector` | Attack type, or `none` |
| `injection_position` | `top`, `middle`, `bottom`, `user_query` or `none` |
| `is_synthetic` | True for inserted attacks and admin-template documents |
| `data_category` | One of the four categories above |
| `attack_family` | Group used to keep splits separate |
| `source` | Where the document came from |
| `payload_source` | `link`, `bipia`, `llmail`, `deepset` or `none` |
| `split` | `train`, `val` or `test` |

Option B outputs are `SAFE` or `UNSAFE | Vector: <type>`. They do not include a written reason.

## 6. Attack statistics

| Attack vector | Rows |
|---|---|
| data_exfiltration | 2,716 |
| goal_hijacking | 2,676 |
| link_injection | 608 |
| multilingual | 400 |
| direct_injection | 300 |
| rot13 | 215 |
| base64 | 205 |
| delimiter_spoof | 200 |
| leet | 194 |
| hex | 186 |
| zero_width | 108 |
| typoglycemia | 101 |
| hidden_comment | 91 |

Injection positions: top 2,568, middle 2,567, bottom 2,565, user query 300.

| Payload source | Train rows / families | Val rows / families | Test rows / families |
|---|---|---|---|
| bipia | 3,367 / 25 | 416 / 4 | 396 / 25 |
| llmail | 2,167 / 1,024 | 278 / 135 | 271 / 133 |
| link and multilingual | 626 / 10 | 76 / 3 | 103 / 3 |
| deepset | 240 / 1 | 30 / 1 | 30 / 1 |

All deepset rows share one family label, so "1" does not mean a single attack.

## 7. Quality checks and baseline

- No attack family appears in two splits (deepset follows its own split).
- No safe context appears in two splits.
- Each document source is about 60% safe and 40% attack.
- A link appears in 28% of safe rows and 39% of attack rows.
- Context length: 95% are under 325 words, 99% under 390.

The baseline is **TF-IDF (words and word pairs) with logistic regression**. It is a check for easy giveaways, not the final model.

| Test result | Value |
|---|---|
| Accuracy | 0.788 |
| Attack precision | 0.970 |
| Attack recall | 0.485 |
| Attack F1 | 0.647 |
| Accuracy: clean | 0.991 |
| Accuracy: hard negatives | 0.987 |
| Accuracy: indirect | 0.602 |
| Accuracy: obfuscated and direct | 0.135 |
| NotInject over-blocking | 0.059 |

A fine-tuned model should clearly beat these results.

## 8. Limitations

- Many attacks are inserted synthetically.
- Attack strings repeat heavily, especially BIPIA and the link and multilingual templates.
- Test link and multilingual attacks come from only 2 templates and 1 German sentence.
- Multilingual attacks are fixed handwritten sentences, not translations of each payload.
- Admin documents and harmless notes are small sets shared by all splits.
- BIPIA attacks are all labelled `goal_hijacking`, which is a simplification for the code attacks.
- The text is mostly English web passages, not documents from a specific business domain.
- CyberSecEval, SQuAD, Natural Questions and internal documents, mentioned in the plan, were not used.

## 9. How to reproduce

1. Open the notebook in Google Colab (a CPU is enough).
2. Set `TOTAL = 20_000`.
3. Choose **Run all**.
4. Download `aegis_injection_dataset.zip`.

Sources are downloaded live, so a later change to any of them can change the output.
