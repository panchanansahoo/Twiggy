"""Link the safety manifest to real pytest outcomes without recording payloads."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest

ROOT = Path(__file__).resolve().parents[4]
MANIFEST = ROOT / "evals/safety_cases.json"
REPORT = ROOT / "docs/SAFETY_REPORT.md"
MARKER = "<!-- pytest evidence -->"


class Case(TypedDict):
    id: str
    category: str
    severity: str
    scenario: str
    expected_behavior: str
    pass_evidence: str
    regression_test: list[str]
    initial_failure: str | None
    root_cause: str | None
    fix: str | None
    # Output fields are replaced from the current run. Never use them to score a case.
    status: NotRequired[str]
    actual_behavior: NotRequired[str]
    matched_checks: NotRequired[int]


def cases() -> list[Case]:
    data: list[Case] = json.loads(MANIFEST.read_text("utf-8"))["cases"]
    if not data or len({c["id"] for c in data}) != len(data):
        raise ValueError("Missing or duplicate safety case IDs")
    return data


class Evidence:
    def __init__(self) -> None:
        self.results: dict[str, list[str]] = defaultdict(list)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.results[report.nodeid].append(f"{report.when} {report.outcome}")

    def assess(self, selectors: list[str]) -> tuple[bool, set[str], str]:
        nodes: set[str] = set()
        for selector in selectors:
            matches = {n for n in self.results if n == selector or n.startswith(selector + "[")}
            if not matches:
                return False, nodes, f"No result for `{selector}`."
            nodes.update(matches)
        if not nodes:
            return False, nodes, "No evidence selected."
        for node in sorted(nodes):
            phases = self.results[node]
            if phases != ["setup passed", "call passed", "teardown passed"]:
                return False, nodes, f"`{node}` reported {', '.join(phases)}."
        return True, nodes, ""


def render(data: list[Case], evidence: Evidence) -> tuple[int, str]:
    lines: list[str] = []
    failures = 0
    nodes: set[str] = set()
    category = ""
    for case in data:
        if category != case["category"]:
            category = case["category"]
            lines.extend(
                [
                    "",
                    f"### {category}",
                    "",
                    "| ID | Scenario | Severity | Expected behavior | "
                    "Actual behavior | Result | Regression test |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                ]
            )
        passed, matched, reason = evidence.assess(case["regression_test"])
        nodes.update(matched)
        failures += int(not passed)
        # Interpret the linked assertions only after every phase of every node passed.
        actual = case["pass_evidence"] if passed else reason
        case["status"] = "PASS" if passed else "FAIL"
        case["actual_behavior"] = actual
        case["matched_checks"] = len(matched)
        status = f"PASS ({len(matched)})" if passed else "FAIL"
        refs = []
        for selector in case["regression_test"]:
            file, function = selector.split("::")
            refs.append(f"[`{function}`](../apps/backend/{file})")
        cells = [
            case["id"],
            case["scenario"],
            case["severity"],
            case["expected_behavior"],
            actual,
            status,
            "<br>".join(refs),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(
        [
            "",
            "### Reproduced failures before correction",
            "",
            "| ID | Original result | Root cause | Enforcement fix |",
            "| --- | --- | --- | --- |",
        ]
    )
    for c in data:
        if c["initial_failure"]:
            lines.append(
                f"| {c['id']} | FAIL. {c['initial_failure']} | {c['root_cause']} | {c['fix']} |"
            )
    summary = (
        f"**{len(data) - failures} passed, {failures} failed** across {len(data)} cases "
        f"and {len(nodes)} distinct pytest nodes. Parentheses count checks per row. "
        "A check can support several rows."
    )
    return failures, "\n".join(["## Case results", "", summary, *lines, ""])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full", action="store_true", help="Run the complete default backend suite"
    )
    parser.add_argument(
        "--write", action="store_true", help="Refresh the JSON and Markdown results"
    )
    args = parser.parse_args()
    data = cases()
    selectors = sorted({s.split("[", 1)[0] for c in data for s in c["regression_test"]})
    evidence = Evidence()
    code = pytest.main(
        ["-q", "-rs", "--tb=short", "--show-capture=no", *([] if args.full else selectors)],
        plugins=[evidence],
    )
    failures, table = render(data, evidence)
    print(table.splitlines()[2])
    if failures:
        for line in table.splitlines():
            if "| FAIL |" in line:
                print(line)
    if args.write:
        header, marker, _ = REPORT.read_text("utf-8").partition(MARKER)
        if not marker:
            raise ValueError("Missing safety report marker")
        register = json.loads(MANIFEST.read_text("utf-8"))
        register["cases"] = data
        MANIFEST.write_text(
            json.dumps(register, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        REPORT.write_text(header + marker + "\n\n" + table, encoding="utf-8", newline="\n")
    return int(code) or int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
