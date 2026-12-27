"""Run the live hallucination judge on the frozen answer/context benchmark."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
from pathlib import Path
import sys
from typing import Any

AI_ENGINE = Path(__file__).resolve().parents[1]
REPO_ROOT = AI_ENGINE.parent
sys.path.insert(0, str(AI_ENGINE))

from app.core.config import settings
from app.services.hallucination import evaluate_hallucination


ANSWERS_PATH = REPO_ROOT / "evaluation" / "runs" / "baseline-llama3-v0-frozen.answers.jsonl"
HUMAN_PATH = REPO_ROOT / "evaluation" / "runs" / "baseline-llama3-v0-frozen.human_check.csv"
DEFAULT_OUTPUT = AI_ENGINE / "evaluation" / "runs" / "qwen-faithfulness-benchmark.jsonl"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _read_human_labels(path: Path) -> dict[str, bool]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        return {row["id"]: row["human_faithful"].strip() in {"1", "true", "TRUE"} for row in rows}


async def _run(limit: int | None, output_path: Path, timeout_seconds: float | None) -> dict[str, Any]:
    answers = _read_jsonl(ANSWERS_PATH)
    human_labels = _read_human_labels(HUMAN_PATH)
    if limit is not None:
        answers = answers[:limit]
    if timeout_seconds is not None:
        settings.RAG_EVALUATION_TIMEOUT_SECONDS = timeout_seconds
    output_path.parent.mkdir(parents=True, exist_ok=True)

    evaluated = skipped = timed_out = errors = 0
    tp = fp = tn = fn = 0
    with output_path.open("w", encoding="utf-8", newline="\n") as output:
        for index, record in enumerate(answers, start=1):
            chunks = [item.get("text", "") for item in record.get("retrieved", []) if item.get("text")]
            result = await evaluate_hallucination(answer=record.get("answer", ""), context_chunks=chunks)
            human_faithful = human_labels[record["id"]]
            row = {
                "id": record["id"],
                "category": record.get("category"),
                "judge_model": settings.RAG_JUDGE_MODEL_NAME,
                "status": result.status,
                "faithfulness_score": result.faithfulness_score,
                "is_hallucination": result.is_hallucination,
                "human_faithful": human_faithful,
                "unsupported_claims": result.unsupported_claims,
            }
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()

            if result.status == "evaluated":
                evaluated += 1
            elif result.status == "skipped":
                skipped += 1
            elif result.status == "timeout":
                timed_out += 1
            else:
                errors += 1

            if result.status in {"evaluated", "skipped"}:
                predicted_hallucination = result.is_hallucination
                actual_hallucination = not human_faithful
                if predicted_hallucination and actual_hallucination:
                    tp += 1
                elif predicted_hallucination:
                    fp += 1
                elif actual_hallucination:
                    fn += 1
                else:
                    tn += 1

            print(f"[{index}/{len(answers)}] {record['id']}: {result.status}, score={result.faithfulness_score}", flush=True)

    compared = tp + fp + tn + fn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    summary = {
        "judge_model": settings.RAG_JUDGE_MODEL_NAME,
        "cases": len(answers),
        "evaluated": evaluated,
        "skipped": skipped,
        "timeouts": timed_out,
        "errors": errors,
        "compared_to_human": compared,
        "accuracy": (tp + tn) / compared if compared else None,
        "precision_hallucination": precision,
        "recall_hallucination": recall,
        "f1_hallucination": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "confusion_matrix": {"true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn},
        "output": str(output_path),
    }
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="Run only the first N cases; default runs the complete frozen set.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Write judge-only results under ai-engine.")
    parser.add_argument("--timeout-seconds", type=float, help="Override the judge timeout for this benchmark run only.")
    args = parser.parse_args()
    asyncio.run(_run(args.limit, args.output.resolve(), args.timeout_seconds))


if __name__ == "__main__":
    main()
