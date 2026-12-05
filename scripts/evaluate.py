from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from controlled_docs.benchmark import evaluate_benchmark
from controlled_docs.config import AppConfig
from controlled_docs.db import initialize_database, session_scope
from controlled_docs.embeddings import get_embedder
from controlled_docs.logging_utils import configure_logging
from controlled_docs.qa import QAService
from controlled_docs.retrieval import RetrievalService


BASELINE = Path("benchmarks/eval_baseline.json")
RESULTS = Path("benchmarks/evaluation.json")
LOWER_IS_BETTER = {"stale_version_citation_rate"}


def regressions(metrics: dict, baseline: dict) -> list[str]:
    """Metrics that moved the wrong way by more than the baseline's tolerance."""
    tol = baseline["tolerance"]
    fails = []
    for name, old in baseline["metrics"].items():
        new = metrics.get(name)
        if new is None:
            fails.append(f"{name}: missing")
        elif name in LOWER_IS_BETTER and new > old + tol:
            fails.append(f"{name}: {new:.3f} vs baseline {old:.3f}")
        elif name not in LOWER_IS_BETTER and new < old - tol:
            fails.append(f"{name}: {new:.3f} vs baseline {old:.3f}")
    if metrics["questions"] != baseline["questions"]:
        fails.append(f"questions: {metrics['questions']} vs baseline {baseline['questions']}")
    return fails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if a metric regresses past benchmarks/eval_baseline.json")
    args = ap.parse_args()
    config = AppConfig.from_env()
    configure_logging(config.log_level)
    session_factory = initialize_database(config)
    embedder = get_embedder(config)
    benchmark_path = Path("data/qa_benchmark.jsonl")
    csv_output_path = Path("artifacts/evaluation_report.csv")
    markdown_output_path = Path("artifacts/evaluation_summary.md")

    with session_scope(session_factory) as session:
        retrieval_service = RetrievalService(session, config, embedder)
        qa_service = QAService(retrieval_service)
        metrics = evaluate_benchmark(
            session,
            qa_service,
            retrieval_service,
            benchmark_path=benchmark_path,
            csv_output_path=csv_output_path,
            markdown_output_path=markdown_output_path,
            top_k=config.retrieval_top_k,
        )
        print(metrics)
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(json.dumps({k: round(v, 4) for k, v in metrics.items()}, indent=2) + "\n")
        if args.check:
            fails = regressions(metrics, json.loads(BASELINE.read_text()))
            for fail in fails:
                print(f"FAIL {fail}")
            print(f"evaluation check: {len(fails)} regression(s)" if fails else "evaluation check: OK")
            if fails:
                sys.exit(1)
        print(f"CSV report: {csv_output_path}")
        print(f"Markdown summary: {markdown_output_path}")


if __name__ == "__main__":
    main()

