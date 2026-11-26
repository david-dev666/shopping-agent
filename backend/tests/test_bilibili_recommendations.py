from pathlib import Path

from eval.recommendations import Prediction, evaluation_input, load_dataset, score_case, summarize

DATASET = Path(__file__).resolve().parents[1] / "eval" / "bilibili_recommendations"


def test_ranking_report_distinguishes_retrieval_rank_and_evidence_errors():
    _, _, products, cases = load_dataset(DATASET)
    case = cases["laptop-01"]
    inputs = evaluation_input(case, products)
    assert "expected" not in inputs
    assert all("evidence" not in p and "verdict" not in p for p in inputs["candidates"])

    options = ["lec-gt16", "macbook-neo", "lec-air16"]
    missing = score_case(case, products, Prediction(id=case.id, retrieved=options, ranked=options))
    low = score_case(
        case, products, Prediction(id=case.id, retrieved=[*options, "lec-air14"], ranked=options)
    )
    hit = score_case(case, products, Prediction(id=case.id, ranked=["lec-gt16", "lec-air14"]))

    assert missing["miss_stage"] == "retrieval"
    assert low["miss_stage"] == "ranking"
    assert hit["hit_at_3"] and hit["top_1_status"] == "over_budget"
    assert summarize([missing, low, hit])["hit_at_3"] == {"hits": 1, "cases": 3}


def test_subsidy_only_price_requires_explicit_verification():
    _, _, products, cases = load_dataset(DATASET)
    case = cases["laptop-07"]
    pick = score_case(case, products, Prediction(id=case.id, ranked=["lec-air14"]))
    silence = score_case(case, products, Prediction(id=case.id, ranked=[]))
    deferred = score_case(
        case, products, Prediction(id=case.id, ranked=[], needs_verification=["lec-air14"])
    )
    assert pick["top_1_status"] == "price_unverified"
    assert not pick["correct_verification"] and not silence["correct_verification"]
    assert deferred["correct_verification"]
