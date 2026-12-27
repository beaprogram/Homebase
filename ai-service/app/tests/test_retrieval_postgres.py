"""The production SQL against a real PostgreSQL with pgvector, using the real migrations and seed listings.

Set TEST_DATABASE_URL to run these; CI does. They erase the database, so its name must end in _test. Similarity comes from made-up vectors,
because these tests are about the filter, the ordering and the agreement with the evaluation code.
"""

import hashlib
import math
import os
import random

import psycopg2
import pytest

from app.config import settings
from app.services.retrieval import retrieve
from eval import corpus

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

QUERIES = corpus.load_jsonl(corpus.HERE / "queries.jsonl") + corpus.load_jsonl(corpus.HERE / "queries_heldout.jsonl")
QUESTIONS = [q["query"] for q in QUERIES] + [
    q["question"] for name in ("answers.jsonl", "answers_heldout.jsonl") for q in corpus.load_jsonl(corpus.HERE / name)
]


def vector(text: str) -> list[float]:
    """A stable made-up unit vector for a text."""
    source = random.Random(hashlib.sha256(text.encode()).digest())
    values = [source.gauss(0, 1) for _ in range(384)]
    size = math.sqrt(sum(v * v for v in values))
    return [round(v / size, 6) for v in values]


@pytest.fixture(scope="module")
def listings():
    if not psycopg2.extensions.parse_dsn(URL)["dbname"].endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must name a database that ends in _test, because these tests erase it")
    seeded = corpus.load_listings()
    with psycopg2.connect(URL) as conn, conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE EXTENSION IF NOT EXISTS vector")
        for name in ("V1__init.sql", "V2__seed_listings.sql"):
            cur.execute((corpus.SEED_SQL.parent / name).read_text(encoding="utf-8"))
        for listing in seeded:
            stored = "[" + ",".join(map(str, vector(listing.title))) + "]"
            cur.execute("UPDATE listings SET embedding = %s WHERE title = %s", (stored, listing.title))
    return seeded


@pytest.fixture(autouse=True)
def database(monkeypatch, listings):
    monkeypatch.setitem(settings.__dict__, "database_url", URL)


def test_the_seed_parser_agrees_with_the_database(listings):
    with psycopg2.connect(URL) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, title, price, bedrooms, bathrooms, sqft, type, neighbourhood, address FROM listings ORDER BY id")
        rows = [(r[0], r[1], float(r[2]), r[3], float(r[4]), *r[5:]) for r in cur.fetchall()]
    assert rows == [
        (x.id, x.title, x.price, x.bedrooms, x.bathrooms, x.sqft, x.type, x.neighbourhood, x.address) for x in listings
    ]


@pytest.mark.parametrize("question", QUESTIONS)
def test_sql_and_the_evaluation_return_the_same_listings_in_the_same_order(listings, question):
    q = vector(question)
    scores = [sum(a * b for a, b in zip(q, vector(x.title))) for x in listings]
    expected, _ = corpus.rank_filtered(listings, scores, question)

    found = retrieve(question, q, top_k=5)

    assert [x.title for x in found.listings] == [x.title for x in expected[:5]]


@pytest.mark.parametrize("query", [q for q in QUERIES if q.get("where")], ids=lambda q: q["id"])
def test_no_returned_listing_breaks_a_labelled_constraint(query):
    found = retrieve(query["query"], vector(query["query"]), top_k=20)
    assert [x.title for x in found.listings if not corpus.satisfies(x, query["where"])] == []


def test_hostile_text_is_only_text(listings):
    retrieve("rentals under $2,000'; DROP TABLE listings; --", vector("x"))
    assert len(retrieve("anything", vector("x"), top_k=20).listings) == len(listings)
