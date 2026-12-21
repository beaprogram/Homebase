"""Retrieval evaluation for the Ask HomeBase panel.

Embeds every seeded listing exactly as data/ingestion/seed_embeddings.py does (title, description,
neighbourhood; all-MiniLM-L6-v2; normalised), embeds each labelled query the way the /ask endpoint
does, and ranks listings by cosine similarity. With normalised vectors and no index, that is the same
order PostgreSQL's `embedding <=> query` produces in app/services/retrieval.py.

The queries in queries.jsonl are synthetic and labelled by hand. None of them is one of the four
demo questions in scripts/build_demo_answers.py, which were used while building the feature.

    python -m eval.retrieval_eval            # from ai-service/, prints a table and writes eval/results.json
"""

from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED_SQL = HERE.parents[1] / "backend" / "src" / "main" / "resources" / "db" / "migration" / "V2__seed_listings.sql"
QUERIES = HERE / "queries.jsonl"
RESULTS = HERE / "results.json"
MODEL = "all-MiniLM-L6-v2"
KS = (1, 3, 5)

_ROW = re.compile(r"\(\s*'((?:[^']|'')*)','((?:[^']|'')*)','((?:[^']|'')*)','((?:[^']|'')*)',")


def load_listings(sql_path: Path = SEED_SQL) -> list[dict]:
    """Title, description and neighbourhood of every seeded listing, in seed order."""
    rows = _ROW.findall(sql_path.read_text(encoding="utf-8"))
    unquote = lambda s: s.replace("''", "'")  # noqa: E731
    return [
        {"title": unquote(t), "description": unquote(d), "neighbourhood": unquote(n)}
        for t, d, _address, n in rows
    ]


def listing_text(listing: dict) -> str:
    """The text seed_embeddings.py embeds for a listing."""
    return f"{listing['title']} {listing['description'] or ''} {listing['neighbourhood'] or ''}".strip()


def load_queries(path: Path = QUERIES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return len(set(ranked[:k]) & relevant) / len(relevant)


def hit_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return 1.0 if set(ranked[:k]) & relevant else 0.0


def reciprocal_rank(ranked: list[str], relevant: set[str]) -> float:
    for position, title in enumerate(ranked, start=1):
        if title in relevant:
            return 1.0 / position
    return 0.0


def ndcg_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    dcg = sum(1.0 / math.log2(i + 2) for i, title in enumerate(ranked[:k]) if title in relevant)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return dcg / ideal if ideal else 0.0


def score(ranked: list[str], relevant: set[str]) -> dict[str, float]:
    out = {f"recall@{k}": recall_at_k(ranked, relevant, k) for k in KS}
    out.update({f"hit@{k}": hit_at_k(ranked, relevant, k) for k in KS})
    out["mrr"] = reciprocal_rank(ranked, relevant)
    out["ndcg@5"] = ndcg_at_k(ranked, relevant, 5)
    return out


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {key: round(sum(r[key] for r in rows) / len(rows), 3) for key in rows[0]}


def evaluate(embed, listings: list[dict], queries: list[dict]) -> dict:
    titles = [listing["title"] for listing in listings]
    unknown = {t for q in queries for t in q["relevant"]} - set(titles)
    if unknown:
        raise ValueError(f"Labels name listings that are not seeded: {sorted(unknown)}")

    listing_vectors = embed([listing_text(listing) for listing in listings])
    per_query, by_category = [], defaultdict(list)
    started = time.perf_counter()
    for q in queries:
        [qv] = embed([q["query"]])
        sims = [sum(a * b for a, b in zip(qv, lv)) for lv in listing_vectors]
        ranked = [titles[i] for i in sorted(range(len(titles)), key=lambda i: -sims[i])]
        metrics = score(ranked, set(q["relevant"]))
        per_query.append({"id": q["id"], "category": q["category"], "query": q["query"],
                          "top5": ranked[:5], "relevant": q["relevant"], **metrics})
        by_category[q["category"]].append(metrics)
    elapsed_ms = (time.perf_counter() - started) * 1000 / len(queries)

    return {
        "model": MODEL,
        "listings": len(listings),
        "queries": len(queries),
        "overall": mean([{k: v for k, v in r.items() if isinstance(v, float)} for r in per_query]),
        "by_category": {c: {"queries": len(rows), **mean(rows)} for c, rows in sorted(by_category.items())},
        "mean_query_ms_cpu": round(elapsed_ms, 1),
        "per_query": per_query,
    }


def main() -> int:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL)
    embed = lambda texts: [v.tolist() for v in model.encode(texts, normalize_embeddings=True)]  # noqa: E731
    report = evaluate(embed, load_listings(), load_queries())
    RESULTS.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"{report['queries']} queries over {report['listings']} listings, {report['model']}")
    print(json.dumps(report["overall"]))
    for category, metrics in report["by_category"].items():
        print(f"  {category:<14} {json.dumps(metrics)}")
    for row in report["per_query"]:
        if row["hit@5"] == 0.0:
            print(f"  MISS {row['id']} {row['query']!r} -> {row['top5'][:3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
