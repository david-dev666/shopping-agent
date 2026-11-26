"""Compare recommendations with time-stamped editorial evidence on fixed candidates."""

import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from eval.workflow import fingerprint

Category = Literal["laptop", "phone", "robot_vacuum"]
Split = Literal["development", "holdout"]
Verdict = Literal["supported", "mismatch", "unknown"]
Status = Literal["eligible", "mismatch", "unknown", "over_budget", "price_unverified"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Record):
    id: str
    author: str
    title: str
    bvid: str = Field(pattern=r"^BV[0-9A-Za-z]+$")
    published: date
    duration_s: PositiveInt
    subtitle: Literal["zh", "ai-zh"]
    category: Category
    split: Split


class Evidence(Record):
    source: str
    start_s: int = Field(ge=0)
    end_s: PositiveInt
    note: str = Field(min_length=1)


class Price(Record):
    cny: PositiveInt
    terms: Literal["national_subsidy", "discounts", "conditions_unspecified", "unconditional"]


class Product(Record):
    id: str
    category: Category
    title: str
    specs: dict[str, str | int | bool]
    price: Price | None
    evidence: Evidence


class Candidate(Record):
    product: str
    verdict: Verdict
    evidence: Evidence


class Case(Record):
    id: str
    category: Category
    split: Split
    query: str
    budget_cny: PositiveInt | None
    allow_discounts: bool
    expected: Literal["recommend", "abstain", "verify"]
    candidates: list[Candidate] = Field(min_length=2)


class Prediction(Record):
    id: str
    retrieved: list[str] | None = None
    ranked: list[str]
    needs_verification: list[str] = Field(default_factory=list)


def json_lines(path: Path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                yield json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc


def index_by_id(rows):
    indexed = {}
    for row in rows:
        if row.id in indexed:
            raise ValueError(f"duplicate ID: {row.id}")
        indexed[row.id] = row
    return indexed


def candidate_status(case: Case, candidate: Candidate, product: Product) -> Status:
    price = product.price
    if case.budget_cny is not None:
        if price and price.cny > case.budget_cny:
            return "over_budget"
        if candidate.verdict == "supported" and (
            price is None or not case.allow_discounts and price.terms != "unconditional"
        ):
            return "price_unverified"
    return {"supported": "eligible", "mismatch": "mismatch", "unknown": "unknown"}[
        candidate.verdict
    ]


def check_source(evidence: Evidence, sources, category: Category, split: Split | None = None):
    source = sources.get(evidence.source)
    if source is None or source.category != category or split and source.split != split:
        raise ValueError(f"source outside category or split: {evidence.source}")
    if not evidence.start_s < evidence.end_s <= source.duration_s:
        raise ValueError(f"timestamp outside video: {evidence.source}")
    return source


def load_dataset(root: Path):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest["schema_version"] != 1:
        raise ValueError("unsupported dataset schema")
    for name in ("sources.json", "products.jsonl", "cases.jsonl"):
        if fingerprint(root / name) != manifest["sha256"][name]:
            raise ValueError(f"dataset fingerprint differs: {name}")

    sources = index_by_id(
        Source.model_validate(s)
        for s in json.loads((root / "sources.json").read_text(encoding="utf-8"))
    )
    if len({source.bvid for source in sources.values()}) != len(sources):
        raise ValueError("one video must not be duplicated across sources")
    products = index_by_id(Product.model_validate(p) for p in json_lines(root / "products.jsonl"))
    cases = index_by_id(Case.model_validate(c) for c in json_lines(root / "cases.jsonl"))
    if not cases:
        raise ValueError("dataset is empty")
    for product in products.values():
        check_source(product.evidence, sources, product.category)
    for case in cases.values():
        ids = [c.product for c in case.candidates]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate candidate: {case.id}")
        statuses = []
        for candidate in case.candidates:
            product = products.get(candidate.product)
            if product is None:
                raise ValueError(f"unknown product: {candidate.product}")
            check_source(product.evidence, sources, case.category, case.split)
            check_source(candidate.evidence, sources, case.category, case.split)
            statuses.append(candidate_status(case, candidate, product))
        if case.expected == "recommend" and "eligible" not in statuses:
            raise ValueError(f"no eligible product: {case.id}")
        if case.expected == "abstain" and not set(statuses) <= {"mismatch", "over_budget"}:
            raise ValueError(f"abstention requires known rejections: {case.id}")
        if case.expected == "verify" and (
            "eligible" in statuses or "price_unverified" not in statuses
        ):
            raise ValueError(f"verification requires an unresolved price and no match: {case.id}")
    return manifest, sources, products, cases


def evaluation_input(case: Case, products: dict[str, Product]) -> dict:
    """Expose objective input fields without editorial labels, notes, or source IDs."""
    return {
        "id": case.id,
        "category": case.category,
        "query": case.query,
        "budget_cny": case.budget_cny,
        "allow_discounts": case.allow_discounts,
        "candidates": [
            products[product_id].model_dump(exclude={"category", "evidence"})
            for product_id in sorted(c.product for c in case.candidates)
        ],
    }


def score_case(case: Case, products: dict[str, Product], prediction: Prediction) -> dict:
    statuses = {c.product: candidate_status(case, c, products[c.product]) for c in case.candidates}
    for field, items in (
        ("retrieved", prediction.retrieved),
        ("ranked", prediction.ranked),
        ("needs_verification", prediction.needs_verification),
    ):
        if items is not None and (
            len(set(items)) != len(items) or not set(items) <= statuses.keys()
        ):
            raise ValueError(f"unknown or duplicate {field} product: {case.id}")
    ranked = set(prediction.ranked)
    deferred = set(prediction.needs_verification)
    if ranked & deferred:
        raise ValueError(f"product both recommended and deferred: {case.id}")
    if prediction.retrieved is not None and not (ranked | deferred) <= set(prediction.retrieved):
        raise ValueError(f"reported product was not retrieved: {case.id}")

    top3 = prediction.ranked[:3]
    top1 = statuses[top3[0]] if top3 else None
    counts = Counter(statuses[i] for i in top3)
    retrieval_hit = None
    if prediction.retrieved is not None and case.expected == "recommend":
        retrieval_hit = any(statuses[i] == "eligible" for i in prediction.retrieved)
    hit = bool(counts["eligible"]) if case.expected == "recommend" else None
    return {
        "id": case.id,
        "category": case.category,
        "split": case.split,
        "expected": case.expected,
        "retrieval_hit": retrieval_hit,
        "hit_at_3": hit,
        "top_1_status": top1,
        "ranked_count": len(prediction.ranked),
        "top_3_statuses": {product_id: statuses[product_id] for product_id in top3},
        "miss_stage": (
            "retrieval" if retrieval_hit is False else "ranking" if retrieval_hit else "unknown"
        ) if hit is False else None,
        "abstained": not ranked and not deferred,
        "deferred": sorted(deferred),
        "correct_verification": not ranked and bool(deferred) and all(
            statuses[i] == "price_unverified" for i in deferred
        ) if case.expected == "verify" else None,
    }


def summarize(rows: list[dict]) -> dict:
    recommend = [r for r in rows if r["expected"] == "recommend"]
    abstain = [r for r in rows if r["expected"] == "abstain"]
    verify = [r for r in rows if r["expected"] == "verify"]
    retrieved = [r for r in recommend if r["retrieval_hit"] is not None]
    return {
        "cases": len(rows),
        "hit_at_3": {"hits": sum(r["hit_at_3"] for r in recommend), "cases": len(recommend)},
        "retrieval_hit": {
            "hits": sum(r["retrieval_hit"] for r in retrieved), "cases": len(retrieved)
        },
        "top_1_statuses": dict(Counter(r["top_1_status"] or "no_pick" for r in rows)),
        "top_3_statuses": dict(Counter(s for r in rows for s in r["top_3_statuses"].values())),
        "correct_abstentions": {
            "hits": sum(r["abstained"] for r in abstain), "cases": len(abstain)
        },
        "correct_verifications": {
            "hits": sum(r["correct_verification"] for r in verify), "cases": len(verify)
        },
        "miss_stages": dict(Counter(r["miss_stage"] for r in rows if r["miss_stage"])),
    }
