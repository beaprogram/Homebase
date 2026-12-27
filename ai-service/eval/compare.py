"""Compares the arms of a saved answer report, one question set at a time. Free: it sends nothing.

    python -m eval.compare eval/results/answers-claude-sonnet-4-6-minilm-all.json
    python -m eval.compare <report> --review review.md    # also writes the model's answers for reading

The development set was read while the feature was built, and the held-out set is no longer clean. Only the
unseen set says how the service does on new questions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from eval.answer_eval import FREE_ARMS, PAID_ARMS, SETS, summarise

NOTES = {"dev": "read during development", "heldout": "no longer clean", "unseen": "the clean one"}


def abstention(rows: list[dict]) -> dict:
    """Right when it declines exactly the questions that the listings cannot answer."""
    wrong_decline = sum(r["answerable_label"] and r["scores"]["abstained"] for r in rows)
    missed_decline = sum(not r["answerable_label"] and not r["scores"]["abstained"] for r in rows)
    return {
        "accuracy": round(1 - (wrong_decline + missed_decline) / len(rows), 3),
        "declined_but_answerable": wrong_decline,
        "answered_but_unanswerable": missed_decline,
    }


def paired(rows: list[dict], baseline: list[dict]) -> dict:
    """The same questions in both arms. A question that only one arm reached is left out."""
    other = {r["id"]: r["scores"]["correct"] for r in baseline}
    pairs = [(r["scores"]["correct"], other[r["id"]]) for r in rows if r["id"] in other]
    return {
        "questions": len(pairs),
        "only_this_correct": sum(a and not b for a, b in pairs),
        "only_baseline_correct": sum(b and not a for a, b in pairs),
    }


def compare(report: dict) -> dict:
    out = {}
    for name in SETS:
        by_arm = {
            arm: rows for arm, all_rows in report["answers"].items() if (rows := [r for r in all_rows if r["set"] == name])
        }
        if not by_arm:
            continue
        out[name] = {}
        for arm, rows in by_arm.items():
            entry = summarise(rows, report["model"]) | {
                "abstention": abstention(rows),
                "answers_citing_unseen_listings": sum(bool(r["scores"]["cited_outside_context"]) for r in rows),
            }
            if arm in PAID_ARMS:
                entry["against"] = {b: paired(rows, by_arm[b]) for b in FREE_ARMS if b in by_arm}
            out[name][arm] = entry
    return out


def text(result: dict, report: dict) -> str:
    value = lambda s: f"{s['value']:.2f}" if s["n"] else "-"  # noqa: E731
    lines = []
    for name, arms in result.items():
        lines += [
            f"## {name} ({NOTES[name]})", "",
            "| Arm | Questions | Correct (95% interval) | Grounded | Citation precision | Citation recall "
            "| Answers with unsupported numbers | Abstention accuracy |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for arm, s in arms.items():
            low, high = s["correct"]["ci95"]
            lines.append(
                f"| {arm} | {s['questions']} | {value(s['correct'])} ({max(low, 0):.2f} to {high:.2f}) | {value(s['grounded'])} "
                f"| {value(s['citation_precision'])} | {value(s['citation_recall'])} "
                f"| {s['answers_with_unsupported_numbers']} | {s['abstention']['accuracy']:.2f} |"
            )
        lines.append("")
        for arm, s in arms.items():
            if "model" in s:
                m = s["model"]
                lines.append(
                    f"- {arm}: {m['requests']} requests, {m['corrected']} corrected, {m['withheld']} replaced by an answer without "
                    f"a model. Median {m['latency_ms_p50']} ms, p95 {m['latency_ms_p95']} ms. {m['input_tokens']} input and "
                    f"{m['output_tokens']} output tokens, ${m['cost_usd']:.4f}."
                )
            for other, p in s.get("against", {}).items():
                lines.append(
                    f"- {arm} against {other}: only {arm} correct on {p['only_this_correct']}, only {other} correct on "
                    f"{p['only_baseline_correct']}, of {p['questions']}."
                )
        lines.append("")
    if not report["model"]:
        return "\n".join(lines) + "\n"
    lines.append(
        f"Model {report['model']}. ${report['counted_against_limit_usd']:.4f} counted against the limit, which includes failed "
        "requests at their highest price."
    )
    if report["stopped_early"]:
        lines.append(f"**Incomplete.** Stopped at {report['stopped_early']}. Do not publish these numbers as a full run.")
    return "\n".join(lines) + "\n"


def review(report: dict) -> str:
    """The scorer only sees numbers, listings and listed phrases. A person has to look for other false statements."""
    lines = ["# Answers to read", "", "Write what the listings do not support under each answer.", ""]
    for arm in PAID_ARMS:
        for r in report["answers"].get(arm, []):
            result = "correct" if r["scores"]["correct"] else "wrong"
            lines += [
                f"## {arm} {r['id']} ({r['set']}, scored {result})", "", r["question"], "", *(f"> {x}" for x in r["answer"].splitlines()),
                "", f"Listings it was given: {', '.join(r['context']) or 'none'}", "", "Unsupported:", "",
            ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--review", type=Path, help="write the model's answers to this file for reading")
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    print(text(compare(report), report))
    if args.review:
        args.review.write_text(review(report), encoding="utf-8")
        print(f"-> {args.review}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
