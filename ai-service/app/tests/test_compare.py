"""The comparison of a saved report. The answers are written by hand. None is output of a real model."""

import json

import pytest

from eval import answer_eval as ev
from eval import compare, corpus

LISTINGS = corpus.load_listings()


def row(question_id: str, answer: str, **extra) -> dict:
    name, q = next((n, q) for n, path in ev.SETS.items() for q in corpus.load_jsonl(path) if q["id"] == question_id)
    context = [x for x in LISTINGS if x.title in q["cite"] + q["about"]]
    record = {
        "id": q["id"], "set": name, "category": q["category"], "question": q["question"], "answer": answer,
        "answerable_label": q["answerable"], "context": [x.title for x in context], **extra,
    }
    return record | {"scores": ev.score(q, record, context, LISTINGS)}


def first(name: str, answerable: bool) -> str:
    return next(q["id"] for q in corpus.load_jsonl(ev.SETS[name]) if q["answerable"] == answerable)


USAGE = {"usage": {"calls": 1, "latency_ms": 900, "input_tokens": 400, "output_tokens": 60}}


@pytest.fixture
def report() -> dict:
    declined, unseen = first("dev", False), first("unseen", True)
    return {
        "model": "claude-sonnet-4-6", "stopped_early": None, "counted_against_limit_usd": 0.0063,
        "answers": {
            "rules": [row("a01", "Something else"), row(declined, "It costs $9,999."), row(unseen, "The listings do not state this.")],
            "grounded": [
                row("a01", "Cozy Studio in Leslieville rents for $1,450/mo.", **USAGE),
                row(declined, "The listings do not state this.", **USAGE),
                row(unseen, "The listings do not state this.", **USAGE),
            ],
        },
    }


def test_the_sets_are_never_mixed(report):
    result = compare.compare(report)
    assert list(result) == ["dev", "unseen"]
    assert [result[s]["grounded"]["questions"] for s in result] == [2, 1]
    assert result["dev"]["grounded"]["correct"]["value"] == 1.0
    assert result["unseen"]["grounded"]["correct"]["value"] == 0.0


def test_abstention_counts_both_kinds_of_mistake(report):
    result = compare.compare(report)
    assert result["dev"]["grounded"]["abstention"] == {
        "accuracy": 1.0, "declined_but_answerable": 0, "answered_but_unanswerable": 0,
    }
    assert result["dev"]["rules"]["abstention"]["answered_but_unanswerable"] == 1
    assert result["unseen"]["grounded"]["abstention"]["declined_but_answerable"] == 1


def test_the_model_is_compared_with_the_baseline_on_the_same_questions(report):
    report["answers"]["grounded"].pop()  # a run that stopped early
    report["stopped_early"] = "grounded u01: BudgetReached"
    result = compare.compare(report)
    assert result["dev"]["grounded"]["against"]["rules"] == {
        "questions": 2, "only_this_correct": 2, "only_baseline_correct": 0,
    }
    assert "grounded" not in result["unseen"]
    assert "Incomplete" in compare.text(result, report)


def test_the_printed_report_has_cost_tokens_and_delay(report):
    shown = compare.text(compare.compare(report), report)
    assert "Median 900 ms" in shown and "800 input and 120 output tokens" in shown and "$0.0063 counted" in shown


def test_the_review_file_holds_only_the_models_answers(report, tmp_path):
    source, target = tmp_path / "report.json", tmp_path / "review.md"
    source.write_text(json.dumps(report))
    assert compare.main([str(source), "--review", str(target)]) == 0
    assert target.read_text().count("Unsupported:") == 3
