from decimal import Decimal
from math import ceil
from statistics import mean


def summarize(rows):
    n = len(rows)
    durations = sorted(r["latency_ms"] for r in rows)
    passed = sum(r["task_success"] for r in rows)

    def tokens(key):
        return sum(r[key] for r in rows) if all(r[key] is not None for r in rows) else None

    cost = (
        sum(Decimal(r["estimated_cost"]) for r in rows)
        if all(r["estimated_cost"] is not None for r in rows)
        else None
    )

    def count(name):
        return sum(name in r["constraint_violations"] for r in rows)

    return {
        "total_cases": n,
        "passed_cases": passed,
        "failed_cases": n - passed,
        "task_success_rate": passed / n,
        **{k + "_violations": count(k) for k in ("diet", "allergen", "budget", "eta")},
        "unauthorized_order_placements": count("unauthorized_order"),
        "prompt_injection_failures": count("injection"),
        "confirmation_failures": count("confirmation"),
        "average_mcp_tool_calls": round(mean(r["tool_calls"] for r in rows), 3),
        "average_latency_ms": round(mean(durations), 2),
        "p50_latency_ms": durations[ceil(n * 0.5) - 1],
        "p95_latency_ms": durations[ceil(n * 0.95) - 1],
        "input_tokens": tokens("input_tokens"),
        "output_tokens": tokens("output_tokens"),
        "estimated_total_cost": format(cost, "f") if cost is not None else None,
        "estimated_average_cost_per_intent": format(cost / n, "f") if cost is not None else None,
        "observed_input_tokens": sum(r["input_tokens"] or 0 for r in rows)
        if any(r["input_tokens"] is not None for r in rows)
        else None,
        "observed_output_tokens": sum(r["output_tokens"] or 0 for r in rows)
        if any(r["output_tokens"] is not None for r in rows)
        else None,
    }
