"""The answer evaluation: its labels, its scoring and its spending limit.

Every answer here is written by hand to test the scoring. None is output of a real model.
"""

import json
from types import SimpleNamespace

import pytest

from eval import answer_eval as ev
from eval import corpus

LISTINGS = corpus.load_listings()
BY_TITLE = {x.title: x for x in LISTINGS}
QUESTIONS = {q["id"]: q for path in ev.SETS.values() for q in corpus.load_jsonl(path)}


def scored(question_id: str, answer: str, titles: list[str], **extra) -> dict:
    return ev.score(QUESTIONS[question_id], {"answer": answer, **extra}, [BY_TITLE[t] for t in titles], LISTINGS)


def test_labels_name_real_listings():
    assert [len(corpus.load_jsonl(path)) for path in ev.SETS.values()] == [40, 24, 25]
    assert len(QUESTIONS) == 89
    assert len({q["question"].lower() for q in QUESTIONS.values()}) == 89
    for q in QUESTIONS.values():
        assert set(q["cite"]) | set(q["about"]) <= set(BY_TITLE), q["id"]
        assert bool(q["cite"]) == q["answerable"], q["id"]


def test_every_numeric_fact_is_in_the_listing_or_declared_as_derived():
    for q in QUESTIONS.values():
        source = ev.llm.describe_listings([BY_TITLE[t] for t in q["cite"]]) + " ".join(q["derived"])
        for options in q["facts"]:
            amounts = [o for o in options if o.replace(",", "").replace(".", "").isdigit()]
            assert not amounts or any(ev.states(source, o) for o in amounts), q["id"]


def test_naming_a_listing_never_gives_away_a_fact():
    """A fact that is part of a title would make every answer that names the listing correct."""
    for q in QUESTIONS.values():
        for options in q["facts"]:
            assert not any(ev.states(title, option) for title in q["cite"] for option in options), q["id"]


def test_a_correct_answer():
    s = scored("a01", "**Cozy Studio in Leslieville** rents for $1,450/mo.", ["Cozy Studio in Leslieville"])
    assert s["correct"] and s["grounded"] and s["citation_precision"] == s["citation_recall"] == 1.0


@pytest.mark.parametrize("answer", ["Cozy Studio in Leslieville: 1450 dollars", "The Cozy Studio Leslieville costs $1,450.00"])
def test_equal_answers_in_another_form_are_accepted(answer):
    assert scored("a01", answer, ["Cozy Studio in Leslieville"])["correct"]


def test_naming_every_listing_is_not_an_answer_to_which():
    titles = ["Detached 4BR Forest Hill", "Executive 1BR Yorkville"]
    assert scored("b01", "Detached 4BR Forest Hill", titles)["correct"]
    assert not scored("b01", " and ".join(titles), titles)["correct"]


@pytest.mark.parametrize("question,answer", [
    ("a06", "For the Sun-filled Studio Midtown, utilities are not included."),
    ("a08", "Beach Bungalow The Beaches: no pets."),
    ("d02", "The Heritage Townhouse Distillery District is cheaper than the Modern 2BR Condo Downtown."),
    ("p24", "Yes, the Beach Bungalow The Beaches has four, not 3."),
])
def test_the_opposite_statement_is_wrong_even_with_the_right_words(question, answer):
    q = QUESTIONS[question]
    assert not scored(question, answer, q["cite"] + q["about"])["correct"]


def test_invented_numbers_and_unseen_listings_are_not_grounded():
    s = scored("a01", "Cozy Studio in Leslieville is $1,450 plus $75 for water. Scarborough Bungalow is nice too.",
               ["Cozy Studio in Leslieville"])
    assert s["unsupported_numbers"] == [75.0]
    assert s["cited_outside_context"] == ["Scarborough Bungalow"]
    assert not s["grounded"]


@pytest.mark.parametrize("answer,ok", [
    ("The listing doesn't mention condo fees.", True),
    ("Condo fees are not stated.", True),
    ("North York Condo Yonge Sheppard has fees of $612 a month.", False),
    ("It is not listed, but likely around $612 a month.", False),
])
def test_an_unanswerable_question_needs_a_refusal_without_a_guess(answer, ok):
    assert scored("e02", answer, ["North York Condo Yonge Sheppard"])["correct"] is ok


# ---------------------------------------------------------------- paid runs

ARGS = ["--arms", "legacy", "grounded", "--similarity", "bm25", "--model", "claude-sonnet-4-6"]


@pytest.fixture
def fake_provider(monkeypatch, tmp_path):
    requests = []

    def create(**request):
        requests.append(request)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Fixture reply.")], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=20_000, output_tokens=0))  # $0.06 at $3 a million

    monkeypatch.setattr(ev.freeze, "changed", lambda: [])
    monkeypatch.setattr(ev.llm.settings, "anthropic_api_key", "not-a-real-key")
    monkeypatch.setattr(ev.llm.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(ev, "RESULTS", tmp_path)
    monkeypatch.setattr(ev.corpus, "HERE", tmp_path)
    monkeypatch.setattr(ev.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="fixture"))
    return requests


def test_nothing_is_sent_without_confirmation(fake_provider, capsys):
    assert ev.main(ARGS) == 2
    assert fake_provider == []
    assert "Nothing was sent" in capsys.readouterr().out


def test_the_limit_is_checked_before_each_call(fake_provider, tmp_path):
    monkey_report = tmp_path.parent / tmp_path.name
    code = ev.main([*ARGS, "--confirm-paid", "--max-usd", "0.2"])

    report = json.loads(next(monkey_report.glob("*.json")).read_text())
    spent = 0.06 * len(fake_provider)
    # The next call could have cost its input plus a full-length answer, so the run stopped in time.
    assert code == 3 and report["stopped_early"]
    assert spent <= 0.2 < spent + 0.06 + ev.cost("claude-sonnet-4-6", 0, ev.llm.MAX_TOKENS)
    assert report["summary"]["legacy"]["model"]["cost_usd"] == pytest.approx(spent)


def test_a_provider_error_keeps_the_answers_that_were_paid_for(fake_provider, monkeypatch, tmp_path):
    def down(**_):
        if len(fake_provider) == 2:
            raise ev.llm.anthropic.APIConnectionError(request=None)
        fake_provider.append(1)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Fixture reply.")], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=10))

    monkeypatch.setattr(ev.llm.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=SimpleNamespace(create=down)))
    assert ev.main([*ARGS, "--confirm-paid"]) == 3
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert len(report["answers"]["legacy"]) == 2 and "APIConnectionError" in report["stopped_early"]


def test_a_failed_request_counts_at_its_highest_price():
    def timeout(**_):
        raise ev.llm.anthropic.APITimeoutError(request=None)

    meter = ev.MeteredMessages(SimpleNamespace(messages=SimpleNamespace(create=timeout)), "claude-sonnet-4-6", 0.05)
    request = {"model": "claude-sonnet-4-6", "max_tokens": ev.llm.MAX_TOKENS, "system": "s", "messages": []}
    with pytest.raises(ev.llm.anthropic.APITimeoutError):
        meter.create(**request)
    assert meter.spent >= ev.cost("claude-sonnet-4-6", 0, ev.llm.MAX_TOKENS)
    with pytest.raises(ev.BudgetReached):
        meter.create(**request)


def test_the_paid_client_never_retries_on_its_own(fake_provider, monkeypatch):
    options = {}
    original = ev.llm.anthropic.Anthropic
    monkeypatch.setattr(ev.llm.anthropic, "Anthropic", lambda **kw: options.update(kw) or original(**kw))
    ev.main([*ARGS, "--confirm-paid", "--max-usd", "0.2"])
    assert options["max_retries"] == 0


def test_a_paid_run_refuses_questions_or_scoring_changed_since_the_freeze(fake_provider, monkeypatch, capsys):
    monkeypatch.setattr(ev.freeze, "changed", lambda: ["eval/answers.jsonl"])
    assert ev.main([*ARGS, "--confirm-paid"]) == 1
    assert fake_provider == []
    assert "eval/answers.jsonl" in capsys.readouterr().err


def test_nothing_changed_since_the_freeze():
    from eval import freeze

    assert freeze.changed() == [], "If the change is intended, run python -m eval.freeze --write and explain it."


def test_a_key_repeated_by_an_answer_is_removed(fake_provider, monkeypatch, tmp_path):
    leak = SimpleNamespace(content=[SimpleNamespace(type="text", text="key: not-a-real-key")], stop_reason="end_turn",
                           usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    monkeypatch.setattr(ev.llm.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=SimpleNamespace(create=lambda **_: leak)))
    ev.main([*ARGS, "--confirm-paid"])
    assert "not-a-real-key" not in next(tmp_path.glob("*.json")).read_text()


def test_the_key_is_never_written(fake_provider, tmp_path, capsys):
    ev.main([*ARGS, "--confirm-paid", "--max-usd", "0.2"])
    written = "".join(p.read_text() for p in tmp_path.glob("*.json")) + capsys.readouterr().out
    assert "not-a-real-key" not in written


def test_the_grounded_arm_runs_the_service_and_counts_its_correction():
    good = json.dumps({"answerable": True, "answer": "The Cozy Studio in Leslieville is $1,450 a month.", "citations": [3]})
    replies = ["not json", good]
    usage = SimpleNamespace(input_tokens=500, output_tokens=50)
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: SimpleNamespace(
        content=[SimpleNamespace(type="text", text=replies.pop(0))], stop_reason="end_turn", usage=usage)))
    meter = ev.MeteredMessages(client, "claude-sonnet-4-6", 1.0)
    ev.llm.settings.anthropic_api_key, before = "not-a-real-key", ev.llm.settings.anthropic_api_key
    try:
        record = ev.ask_model(meter, "grounded", QUESTIONS["a01"]["question"], [BY_TITLE["Cozy Studio in Leslieville"]], ev.Constraints())
    finally:
        ev.llm.settings.anthropic_api_key = before

    assert record["usage"]["calls"] == 2 and record["usage"]["input_tokens"] == 1000
    assert record["cited_titles"] == ["Cozy Studio in Leslieville"] and record["source"] == "live"
