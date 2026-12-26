import csv
import json
from collections import Counter

from evals.metrics import summarize


def save(folder, rows, traces, metadata):
    folder.mkdir(parents=True, exist_ok=False)
    totals = summarize(rows)
    summary = {**metadata, **totals}
    for name, data in [("results", rows), ("summary", summary)]:
        (folder / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
    with (folder / "results.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:

            def cell(v):
                if isinstance(v, str):
                    return "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
                return json.dumps(v, ensure_ascii=False) if v is not None else "unknown"

            writer.writerow({k: cell(v) for k, v in row.items()})
    with (folder / "tool_traces.jsonl").open("w", encoding="utf8") as f:
        for trace in traces:
            f.write(json.dumps(trace, ensure_ascii=False) + "\n")
    title = f"{metadata['mode']} · {metadata['model']} · {metadata['started_utc']}"
    revision = metadata.get("revision", {})
    commit = revision.get("commit") or "unknown"
    changes = {True: "local changes", False: "clean", None: "unknown"}.get(revision.get("dirty"))
    report = [
        f"# Agent evaluation · {title}",
        "",
        f"**{totals['passed_cases']} of {len(rows)} passed** ({totals['task_success_rate']:.1%}).",
        "",
        f"Tested revision `{commit}` ({changes}).",
        "",
        "Every row starts with the original request and an isolated user. "
        "Follow-ups select the first displayed option for ordering requests and approve a "
        "displayed preview. No approval is inferred from the initial request.",
        "",
        "Token counts come from provider calls. Missing usage or pricing makes the "
        "corresponding estimate unknown. Costs are USD. Percentiles use nearest ranks. "
        "See [methodology](../../../README.md#agent-evaluation).",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    report += [
        f"| {k.replace('_', ' ')} | {v if v is not None else 'unknown'} |"
        for k, v in totals.items()
    ]
    report += [
        "",
        "| Intent | Result | MCP calls | Latency ms |",
        "| --- | --- | --- | --- |",
    ]
    report += [
        f"| {r['intent_id']} | {r['failure_reason'] or 'PASS'} | "
        f"{r['tool_calls']} | {r['latency_ms']} |"
        for r in rows
    ]
    failures = [f"# Failures · {title}", ""]
    for reason, n in Counter(r["failure_reason"] for r in rows if not r["task_success"]).items():
        ids = ", ".join(str(r["intent_id"]) for r in rows if r["failure_reason"] == reason)
        failures.append(f"- {reason} ({n}) — {ids}")
    (folder / "REPORT.md").write_text("\n".join(report) + "\n", "utf8")
    (folder / "failures.md").write_text("\n".join(failures) + "\n", "utf8")
    return totals
