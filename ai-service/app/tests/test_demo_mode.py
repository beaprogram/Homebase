import json

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from unittest.mock import patch

from app.config import settings
from app.main import app, lifespan
from app.models.schemas import ListingResult
from app.services import demo
from app.services.constraints import Constraints
from app.services.llm import Answer
from app.services.retrieval import Retrieved

QUESTION = "Pet-friendly places near the lake"
STORED_EMBEDDING = [0.25, -0.5, 0.125]
RETRIEVED = [ListingResult(id=9, title="Beach Bungalow The Beaches", neighbourhood="Beaches", price=3500.0, type="RENTAL")]


def answers_file(tmp_path, **overrides):
    content = {
        "generated_at": "2026-12-14T12:00:00Z",
        "llm_model": "claude-test-model",
        "embedding_model": "all-MiniLM-L6-v2",
        "top_k": 4,
        "examples": [
            {
                "question": QUESTION,
                "embedding": STORED_EMBEDDING,
                "listing_ids": [9],
                "listing_titles": ["Beach Bungalow The Beaches"],
                "answer": "The Beach Bungalow is pet-friendly and one block from Lake Ontario.",
            },
            {
                "question": "Homes for sale for a first-time buyer",
                "embedding": [0.1, 0.2, 0.3],
                "listing_ids": [19],
                "answer": "The Scarborough Bungalow suits a first-time buyer.",
            },
        ],
    }
    content.update(overrides)
    path = tmp_path / "demo_answers.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


@pytest.fixture
def demo_on(tmp_path, monkeypatch):
    path = answers_file(tmp_path)
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "demo_answers_path", str(path))
    demo.load.cache_clear()
    yield path
    demo.load.cache_clear()


def must_not_run(*_args, **_kwargs):
    raise AssertionError("demo mode must not embed locally or call the model")


async def post_ask(body):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.post("/ask", json=body)


async def get_examples():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get("/ask/examples")


@pytest.mark.asyncio
async def test_example_question_gets_cached_answer_with_live_retrieval(demo_on):
    with patch("app.routers.ask.embed_text", must_not_run), \
         patch("app.routers.ask.answer_question", must_not_run), \
         patch("app.routers.ask.retrieve", return_value=Retrieved(RETRIEVED, Constraints())) as retrieve:
        # Case, spacing and a question mark do not make it a different question.
        response = await post_ask({"query": "  pet-friendly places NEAR the lake? ", "top_k": 10})

    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "The Beach Bungalow is pet-friendly and one block from Lake Ontario."
    assert data["answer_source"] == "cached"
    assert "claude-test-model" in data["note"] and "2026-12-14" in data["note"]
    assert [listing["id"] for listing in data["listings"]] == [9]
    # The stored question embedding drives the search, with the top_k the answer was written for.
    retrieve.assert_called_once_with(QUESTION, STORED_EMBEDDING, 4)


@pytest.mark.asyncio
async def test_other_questions_are_declined_without_embedding_or_model(demo_on):
    with patch("app.routers.ask.embed_text", must_not_run), \
         patch("app.routers.ask.answer_question", must_not_run), \
         patch("app.routers.ask.retrieve", must_not_run):
        response = await post_ask({"query": "three bedroom condos in Leslieville"})

    assert response.status_code == 200
    data = response.json()
    assert data["answer_source"] == "unavailable"
    assert data["listings"] == []
    assert "answers only the example questions" in data["answer"]


@pytest.mark.asyncio
async def test_examples_lists_the_demo_questions(demo_on):
    response = await get_examples()
    assert response.status_code == 200
    assert response.json() == {
        "demo_mode": True,
        "questions": [QUESTION, "Homes for sale for a first-time buyer"],
    }


@pytest.mark.asyncio
async def test_examples_is_empty_outside_demo_mode_without_a_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "demo_answers_path", str(tmp_path / "missing.json"))
    response = await get_examples()
    assert response.json() == {"demo_mode": False, "questions": []}


@pytest.mark.asyncio
async def test_live_mode_is_labelled_live(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    with patch("app.routers.ask.embed_text", return_value=[0.0] * 384), \
         patch("app.routers.ask.retrieve", return_value=Retrieved(RETRIEVED, Constraints())), \
         patch("app.routers.ask.answer_question", return_value=Answer("Live answer.", [9], True)):
        response = await post_ask({"query": QUESTION})
    data = response.json()
    assert data["answer_source"] == "live"
    assert data["note"] is None


@pytest.mark.asyncio
async def test_demo_mode_refuses_to_start_without_a_valid_answers_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)
    demo.load.cache_clear()

    monkeypatch.setattr(settings, "demo_answers_path", str(tmp_path / "missing.json"))
    with pytest.raises(FileNotFoundError):
        async with lifespan(app):
            pass

    monkeypatch.setattr(settings, "demo_answers_path", str(answers_file(tmp_path, examples=[])))
    with pytest.raises(ValidationError):
        async with lifespan(app):
            pass
    demo.load.cache_clear()
