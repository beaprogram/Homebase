"""Answers for the free public demo, enabled with DEMO_MODE=true.

The free host runs without the local embedding model (it needs PyTorch and more memory than the
free plan has) and without a Claude API key. So the demo answers a fixed set of example questions.
scripts/build_demo_answers.py runs the real pipeline for each one ahead of time and stores the
question's embedding, the listings it retrieved and Claude's answer in demo_answers.json.

At request time the stored embedding drives a live pgvector search against the database, and the
stored answer is returned beside those results, labelled as cached. Any other question gets an
explanation instead of an answer.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

BUNDLED_PATH = Path(__file__).resolve().parent.parent / "demo_answers.json"


class DemoExample(BaseModel):
    question: str = Field(min_length=3)
    embedding: list[float] = Field(min_length=1)
    listing_ids: list[int]
    listing_titles: list[str] = []
    citations: list[int] = []
    answer: str = Field(min_length=1)


class DemoAnswers(BaseModel):
    generated_at: str
    llm_model: str
    embedding_model: str
    top_k: int = Field(ge=1, le=20)
    examples: list[DemoExample] = Field(min_length=1)


def resolve_path(configured: str) -> Path:
    return Path(configured) if configured else BUNDLED_PATH


@lru_cache(maxsize=4)
def load(path: Path) -> DemoAnswers:
    """Reads and validates the answers file. Raises if it is missing or malformed."""
    return DemoAnswers.model_validate_json(path.read_text(encoding="utf-8"))


def normalise(question: str) -> str:
    """Case, surrounding punctuation and spacing do not make a different question."""
    return " ".join(question.lower().strip(" ?.!").split())


def find(answers: DemoAnswers, question: str) -> DemoExample | None:
    key = normalise(question)
    return next((example for example in answers.examples if normalise(example.question) == key), None)
