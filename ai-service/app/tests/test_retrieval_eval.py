"""The retrieval evaluation's metrics and data, without downloading a model."""

import pytest

from eval import corpus
from eval import retrieval_eval as ev

LISTINGS = corpus.load_listings()
SETS = {name: corpus.load_jsonl(path) for name, path in ev.SETS.items()}


def test_seed_parsing_finds_all_twenty_listings():
    assert len(LISTINGS) == 20
    first = LISTINGS[0]
    assert (first.title, first.bedrooms, first.bathrooms, first.sqft) == ("Bright 1BR in the Annex", 1, 1.0, 600)
    assert corpus.embedded_text(first).endswith("Annex")


def test_the_sets_are_complete_and_do_not_overlap():
    demo = {"2-bedroom rentals near transit under $2,500", "Pet-friendly places near the lake",
            "Homes for sale under $800,000 for a first-time buyer", "Luxury rentals with a rooftop or concierge"}
    texts = {name: {q["query"] for q in queries} for name, queries in SETS.items()}

    assert {name: len(t) for name, t in texts.items()} == {"dev": 30, "heldout": 32}
    assert not texts["dev"] & texts["heldout"]
    assert not (texts["dev"] | texts["heldout"]) & demo


@pytest.mark.parametrize("query", SETS["dev"] + SETS["heldout"], ids=lambda q: q["id"])
def test_every_relevant_listing_meets_the_labelled_constraints(query):
    allowed = {x.title for x in LISTINGS if corpus.satisfies(x, query["where"])}
    assert set(query["relevant"]) <= allowed
    if query["category"] in ("no_match",) or query["id"] in ("q28", "h01", "h02", "h03", "h04"):
        assert set(query["relevant"]) == allowed


def test_metrics_on_a_known_ranking():
    ranked = LISTINGS[:5]
    a, b = ranked[1].title, LISTINGS[10].title
    s = ev.score(ranked, {"relevant": [a, b], "where": {"bedrooms": 2}})

    assert s["recall@3"] == s["recall@5"] == 0.5
    assert s["mrr@5"] == 0.5 and s["precision@5"] == 0.2
    assert s["violations@5"] == 0.8


def test_a_question_without_a_match_is_scored_on_returning_nothing():
    assert ev.score([], {"relevant": []}) == {"empty_when_nothing_matches": 1.0}
    assert ev.score(LISTINGS, {"relevant": []}) == {"empty_when_nothing_matches": 0.0}


def test_the_filter_removes_every_violation_whatever_the_similarity():
    zero = type("Zero", (), {"name": "zero", "scores": lambda self, q: [0.0] * len(LISTINGS)})()
    for queries in SETS.values():
        report = ev.evaluate(zero, LISTINGS, queries)
        assert report["overall"]["after"]["violations@5"] == 0.0 < report["overall"]["before"]["violations@5"]
