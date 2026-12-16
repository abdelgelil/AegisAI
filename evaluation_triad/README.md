# AegisAI RAG evaluation (baseline-v0)
- golden_v0.json: 50 questions. runs/: frozen answers, judge results, human labels.
- c2 confidence: AUROC 0.61. High = supported by retrieved text, not verified correct.
- c3 contradiction check (experimental): AUROC 0.71, High 16/17 correct, 12 false alarms.
- c3 was designed after seeing failures on these 50; test it on new questions.
- q047 and q049 did not retrieve pto-and-leave-policy.
- Do not regenerate the frozen answers.
