"""Writes app/demo_answers.json, the cached answers that DEMO_MODE serves (see app/services/demo.py).

Each example question goes through the same pipeline as POST /ask: the local embedding model, a
pgvector search over the listings, and Claude. The question's embedding is stored rounded to six
decimals, and the search here already uses the rounded vector, so the live demo's search with the
stored vector repeats this one exactly on the same data.

Needs the full requirements (requirements.txt, including sentence-transformers), a database whose
listings have embeddings (data/ingestion/seed_embeddings.py) and ANTHROPIC_API_KEY. It refuses to
run without the key, because the no-key fallback text is not an answer worth caching.

Run from ai-service/, with the key in ai-service/.env (git-ignored) or the environment:
    DATABASE_URL=postgresql://... python -m scripts.build_demo_answers
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from app.config import settings
from app.services import demo
from app.services.embedding import embed_text
from app.services.llm import answer_question
from app.services.retrieval import retrieve

TOP_K = 5
EXAMPLES = [
    "2-bedroom rentals near transit under $2,500",
    "Pet-friendly places near the lake",
    "Homes for sale under $800,000 for a first-time buyer",
    "Luxury rentals with a rooftop or concierge",
]


def main() -> int:
    if not settings.anthropic_api_key:
        print("ANTHROPIC_API_KEY is not set. Put it in ai-service/.env or the environment.", file=sys.stderr)
        return 1

    examples = []
    for question in EXAMPLES:
        embedding = [round(value, 6) for value in embed_text(question)]
        found = retrieve(question, embedding, TOP_K)
        listings = found.listings
        if not listings:
            print(f"No listings retrieved for {question!r}; are embeddings seeded?", file=sys.stderr)
            return 1
        answer = answer_question(question, listings, found.constraints)
        if answer.source != "live":
            print(f"No usable model answer for {question!r}: {answer.note}", file=sys.stderr)
            return 1
        examples.append(
            {
                "question": question,
                "embedding": embedding,
                "listing_ids": [listing.id for listing in listings],
                "listing_titles": [listing.title for listing in listings],
                "answer": answer.text,
                "citations": answer.citations,
            }
        )
        print(f"{question}\n  -> {', '.join(listing.title for listing in listings)}")

    content = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "llm_model": settings.llm_model,
        "embedding_model": settings.embedding_model,
        "top_k": TOP_K,
        "examples": examples,
    }
    demo.DemoAnswers.model_validate(content)
    demo.BUNDLED_PATH.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(examples)} examples to {demo.BUNDLED_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
