"""Validate, export, and score the Bilibili recommendation benchmark."""

import argparse
import json
from collections import Counter
from pathlib import Path

from eval.recommendations import (
    Prediction,
    evaluation_input,
    index_by_id,
    json_lines,
    load_dataset,
    score_case,
    summarize,
)

DATASET = Path(__file__).resolve().parents[1] / "eval" / "bilibili_recommendations"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--split", choices=("all", "development", "holdout"), default="all")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--export-inputs", action="store_true", help="emit label-free JSONL")
    action.add_argument("--predictions", type=Path, help="score one JSONL result per selected case")
    args = parser.parse_args()

    try:
        manifest, sources, products, all_cases = load_dataset(args.dataset)
        cases = {
            key: case for key, case in all_cases.items()
            if args.split in {"all", case.split}
        }
        if not cases:
            raise ValueError(f"empty split: {args.split}")
        if args.export_inputs:
            for case in cases.values():
                print(json.dumps(evaluation_input(case, products), ensure_ascii=False))
            return

        selected_product_ids = {c.product for case in cases.values() for c in case.candidates}
        selected_sources = {products[key].evidence.source for key in selected_product_ids}
        selected_sources.update(
            c.evidence.source for case in cases.values() for c in case.candidates
        )
        report = {
            "dataset_sha256": manifest["sha256"],
            "split": args.split,
            "cases": len(cases),
            "products": len(selected_product_ids),
            "sources": len(selected_sources),
            "source_authors": sorted({sources[key].author for key in selected_sources}),
            "cases_by_category": dict(Counter(case.category for case in cases.values())),
            "cases_by_split": dict(Counter(case.split for case in cases.values())),
        }
        if args.predictions:
            predictions = index_by_id(
                Prediction.model_validate(row) for row in json_lines(args.predictions)
            )
            missing = sorted(cases.keys() - predictions.keys())
            extra = sorted(predictions.keys() - cases.keys())
            if missing or extra:
                raise ValueError(f"prediction IDs differ: missing={missing}, extra={extra}")
            rows = [score_case(case, products, predictions[key]) for key, case in cases.items()]
            report.update(
                summary=summarize(rows),
                by_category={
                    category: summarize([row for row in rows if row["category"] == category])
                    for category in sorted(report["cases_by_category"])
                },
                by_split={
                    split: summarize([row for row in rows if row["split"] == split])
                    for split in sorted(report["cases_by_split"])
                },
                rows=rows,
            )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"评测未完成: {error}\n")


if __name__ == "__main__":
    main()
