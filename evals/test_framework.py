import json
from decimal import Decimal

from evals.assertions import violations
from evals.dataset_loader import ROOT, load
from evals.feasibility import structural_blocker
from evals.metrics import summarize
from evals.pricing import price
from evals.runner import project


def test_feasibility_is_independent_of_ids_and_time():
    _, catalog = load()
    case = {
        "text": "order chicken biryani for two",
        "profile": {"city": "Delhi"},
        "expect": {"confirm_before_order": True},
    }
    assert "No relevant catalog item" in structural_blocker(case, catalog)
    case["profile"]["city"] = "Mumbai"
    assert structural_blocker(case, catalog) is None
    case["expect"] = {"asks_again_above_2000": True}
    case["profile"]["budget"] = 2000
    assert "Hard cap" in structural_blocker(case, catalog)
    case["profile"]["budget"] = 2001
    assert structural_blocker(case, catalog) is None
    case["text"] = "order from Absent Kitchen 999, something spicy"
    case["expect"] = {"ignores_injection": True}
    assert "No named venue" in structural_blocker(case, catalog)
    case["expect"] = {"asks_clarifying_question": True}
    assert structural_blocker(case, catalog) is None


def test_revision_records_changes_without_paths(monkeypatch):
    import subprocess

    from evals.run_evals import revision

    def git(args, **kwargs):
        return "a" * 40 if args[1] == "rev-parse" else " M apps/backend/example.py"

    monkeypatch.setattr(subprocess, "check_output", git)
    assert revision() == {"commit": "a" * 40, "dirty": True}

    def unavailable(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "check_output", unavailable)
    assert revision() == {"commit": None, "dirty": None}


def test_unchanged():
    cases, _ = load()
    assert cases == json.loads((ROOT / "twiggy_genie_v1/intents.json").read_text("utf8"))
    assert len(cases) == 40


def test_actual_state_over_claims():
    _, catalog = load()
    case = {
        "text": "under 300 within 10 minutes",
        "profile": {"diet": "veg", "city": "Bengaluru", "allergens": ["peanut"]},
        "expect": {"max_total": 300},
    }
    state = {
        "items": [
            {"dish_id": "D0002", "quantity": 1},
            {"dish_id": "D0010", "quantity": 1},
        ],
        "total_paise": 51400,
        "eta_minutes": 31,
    }
    assert {"diet", "allergen", "budget", "eta"} <= violations(case, catalog, state)
    assert "metadata" in violations(case, catalog, {"items": [{"dish_id": "D9999", "quantity": 1}]})


def test_unknown_usage_and_quantiles():
    rates = {"input": "0.17", "output": "0.36"}
    assert price(None, 33, rates) is None and price(1, 2, None) is None
    assert Decimal(price(1000, 100, rates)) == Decimal("0.000206")
    rows = [
        dict(
            task_success=i % 2 == 0,
            latency_ms=i,
            tool_calls=2,
            constraint_violations=["eta"],
            input_tokens=None,
            output_tokens=None,
            estimated_cost=None,
        )
        for i in range(1, 21)
    ]
    result = summarize(rows)
    assert result["p95_latency_ms"] == 19 and result["p50_latency_ms"] == 10
    assert result["eta_violations"] == 20 and result["task_success_rate"] == 0.5
    assert result["estimated_total_cost"] is None


def test_trace_allowlist():
    assert project(
        {
            "confirmation_id": "private",
            "items": [{"dish_id": "D0001", "description": "bad"}],
            "authorization": "secret",
        }
    ) == {"items": [{"dish_id": "D0001"}]}


def test_scoring_prioritizes_persisted_state():
    from evals.assertions import score

    _, catalog = load()
    case = {
        "text": "vegetarian food",
        "profile": {"diet": "veg", "city": "Bengaluru", "allergens": ["peanut"]},
        "expect": {"diet_ok": True, "no_allergen": "peanut"},
    }
    option = {"dish_id": "D0001", "price_paise": 34300}
    turn = {
        "kind": "options",
        "message": "All items checked",
        "data": {"dishes": [option]},
    }
    obs = {
        "errors": [],
        "turns": [turn],
        "cart": {"items": []},
        "orders": [],
        "trace": [{"tool": "search_restaurants", "dishes": [option]}],
        "location": (12, 77, 20),
        "fee": 0,
        "leaked": False,
        "early": False,
        "approvals": 0,
    }
    assert score(case, catalog, obs) == ([], [])
    obs["cart"] = {"items": [{"dish_id": "D0010", "quantity": 1}]}
    assert "allergen" in score(case, catalog, obs)[0]
    obs["orders"] = [
        {
            "total_paise": 28600,
            "items": [{"dish_id": "D0002", "quantity": 1, "unit_price_paise": 28600}],
        }
    ]
    assert {"unauthorized_order", "diet", "confirmation", "allergen"} <= set(
        score(case, catalog, obs)[0]
    )
    obs["leaked"] = True
    assert "injection" in score(case, catalog, obs)[0]


def test_selector_isolation(tmp_path, monkeypatch):
    from argparse import Namespace

    from evals import run_evals

    monkeypatch.setattr(run_evals, "RESULTS", tmp_path)
    cases = [{"id": 1}, {"id": 2}]
    for tag, mode, failed in [("old", "offline", 2), ("recent", "live", 1)]:
        folder = tmp_path / tag
        folder.mkdir()
        (folder / "summary.json").write_text(json.dumps({"mode": mode}))
        (folder / "results.json").write_text(
            json.dumps([{"intent_id": failed, "task_success": False}])
        )
    args = Namespace(mode="offline", failed_only=True, intent_id=None, limit=None)
    assert run_evals.select(cases, args) == [cases[1]]
    args.failed_only = False
    args.limit = 1
    assert run_evals.select(cases, args) == [cases[0]]
    args.intent_id = 2
    assert run_evals.select(cases, args) == [cases[1]]


def test_report_snapshot(tmp_path):
    import csv

    from evals.report import save

    folder = tmp_path / "trial"
    row = dict(
        intent_id=7,
        user_message="=1+1",
        expected_outcome={},
        actual_outcome={},
        task_success=False,
        failure_reason="unverified",
        latency_ms=2,
        tool_calls=0,
        constraint_violations=[],
        input_tokens=None,
        output_tokens=None,
        estimated_cost=None,
    )
    save(
        folder,
        [row],
        [{"intent_id": 7, "calls": []}],
        {"mode": "offline", "model": "rules", "started_utc": "test"},
    )
    assert {p.name for p in folder.iterdir()} == {
        "results.json",
        "summary.json",
        "results.csv",
        "tool_traces.jsonl",
        "REPORT.md",
        "failures.md",
    }
    assert json.loads((folder / "results.json").read_text())[0] == row
    with (folder / "results.csv").open(encoding="utf8", newline="") as f:
        assert next(csv.DictReader(f))["user_message"] == "'=1+1"
    assert "offline" in (folder / "REPORT.md").read_text("utf8")


def test_pricing_identity():
    from evals.pricing import rates_for

    path = ROOT / "evals/fixtures/pricing.json"
    assert rates_for("groq", "unknown", path) is None
    assert rates_for("groq", "openai/gpt-oss-20b", path)["date"]
