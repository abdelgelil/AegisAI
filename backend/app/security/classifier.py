"""G2 model: fine-tuned DeBERTa that scores a document chunk for prompt injection.

Disabled unless INJECTION_MODEL_DIR is set. Model files are never committed.
Once enabled it fails closed: if it cannot load or score, the upload fails.
torch and transformers are imported lazily (requirements-ml.txt).
"""

from __future__ import annotations

import threading

from app.core.config import settings

# A long chunk is scored in overlapping windows; the worst window decides.
_STRIDE = 128
_BATCH = 8


class InjectionClassifier:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self._tokenizer = None

    @property
    def enabled(self) -> bool:
        return bool(settings.INJECTION_MODEL_DIR)

    def _load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            path = settings.INJECTION_MODEL_DIR
            self._tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
            model = AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True)
            self._model = model.float().eval()

    def scores(self, texts: list[str]) -> list[float]:
        """Probability of injection (label 1) for each text."""
        if not texts:
            return []
        try:
            import torch

            self._load()
            encoded = self._tokenizer(
                texts,
                truncation=True,
                max_length=settings.INJECTION_MAX_TOKENS,
                stride=_STRIDE,
                return_overflowing_tokens=True,
                padding=True,
                return_tensors="pt",
            )
            owners = encoded.pop("overflow_to_sample_mapping").tolist()
            worst = [0.0] * len(texts)
            with torch.inference_mode():
                for start in range(0, len(owners), _BATCH):
                    batch = {key: value[start:start + _BATCH] for key, value in encoded.items()}
                    probabilities = torch.softmax(self._model(**batch).logits, dim=-1)[:, 1].tolist()
                    for owner, probability in zip(owners[start:start + _BATCH], probabilities):
                        worst[owner] = max(worst[owner], probability)
            return worst
        except Exception as exc:
            raise RuntimeError("Injection classifier is unavailable") from exc


injection_classifier = InjectionClassifier()
