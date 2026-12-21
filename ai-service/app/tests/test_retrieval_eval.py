"""The retrieval evaluation's metrics and data, without downloading a model."""

from eval import retrieval_eval as ev


def test_seed_parsing_finds_all_twenty_listings():
    listings = ev.load_listings()

    assert len(listings) == 20
    assert listings[0]["title"] == "Bright 1BR in the Annex"
    assert ev.listing_text(listings[0]).endswith("Annex")


def test_every_label_names_a_seeded_listing_and_no_demo_question_is_reused():
    titles = {listing["title"] for listing in ev.load_listings()}
    queries = ev.load_queries()
    demo = {"2-bedroom rentals near transit under $2,500", "Pet-friendly places near the lake",
            "Homes for sale under $800,000 for a first-time buyer", "Luxury rentals with a rooftop or concierge"}

    assert len(queries) == 30
    assert all(set(q["relevant"]) <= titles for q in queries)
    assert not {q["query"] for q in queries} & demo


def test_metrics_on_a_known_ranking():
    ranked = ["a", "b", "c", "d", "e"]

    assert ev.recall_at_k(ranked, {"b", "z"}, 3) == 0.5
    assert ev.hit_at_k(ranked, {"e"}, 3) == 0.0
    assert ev.reciprocal_rank(ranked, {"c"}) == 1 / 3
    assert ev.ndcg_at_k(ranked, {"a"}, 5) == 1.0
    assert 0 < ev.ndcg_at_k(ranked, {"b"}, 5) < 1


def test_evaluate_ranks_with_the_given_embedding():
    listings = [{"title": "x", "description": "", "neighbourhood": ""},
                {"title": "y", "description": "", "neighbourhood": ""}]
    queries = [{"id": "1", "category": "c", "query": "find y", "relevant": ["y"]}]

    def embed(texts):
        return [[1.0, 0.0] if t.startswith("x") else [0.0, 1.0] for t in texts]

    report = ev.evaluate(embed, listings, queries)

    assert report["overall"]["mrr"] == 1.0
    assert report["per_query"][0]["top5"] == ["y", "x"]
