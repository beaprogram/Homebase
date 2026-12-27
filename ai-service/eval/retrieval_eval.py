"""Retrieval evaluation for the Ask HomeBase panel: similarity only, against filters plus similarity.

Both systems see the same questions, the same similarity scores and the same labels.

    python -m eval.retrieval_eval                            # MiniLM, as in production. Needs the model
    python -m eval.retrieval_eval --similarity bm25          # no download
    python -m eval.retrieval_eval --set heldout

Sets
    dev      30 questions that were used while building the feature
    heldout  32 questions that were written and committed before the filter code existed
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

from eval import corpus

SETS = {"dev": corpus.HERE / "queries.jsonl", "heldout": corpus.HERE / "queries_heldout.jsonl"}
RESULTS = corpus.HERE / "results"
TOP_K = 5


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return len(set(ranked[:k]) & relevant) / len(relevant)


def reciprocal_rank(ranked: list[str], relevant: set[str]) -> float:
    return next((1.0 / i for i, title in enumerate(ranked, 1) if title in relevant), 0.0)


def score(ranked: list, query: dict) -> dict[str, float]:
    """Metrics for one ranking. Each metric appears only for the questions it is defined for."""
    relevant, returned = set(query["relevant"]), ranked[:TOP_K]
    titles = [x.title for x in returned]
    if not relevant:
        return {"empty_when_nothing_matches": float(not returned)}
    out = {
        "recall@3": recall_at_k(titles, relevant, 3),
        "recall@5": recall_at_k(titles, relevant, 5),
        "mrr@5": reciprocal_rank(titles, relevant),
        "precision@5": len(set(titles) & relevant) / len(titles) if titles else 0.0,
    }
    if query.get("where"):
        broken = [x for x in returned if not corpus.satisfies(x, query["where"])]
        out["violations@5"] = len(broken) / len(returned) if returned else 0.0
    return out


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    values = defaultdict(list)
    for row in rows:
        for name, value in row.items():
            values[name].append(value)
    return {name: round(sum(v) / len(v), 3) for name, v in values.items()}


def evaluate(similarity, listings: list, queries: list[dict]) -> dict:
    known = {x.title for x in listings}
    if unknown := {t for q in queries for t in q["relevant"]} - known:
        raise ValueError(f"Labels name listings that are not seeded: {sorted(unknown)}")

    rows, timing = [], defaultdict(list)
    for q in queries:
        started = time.perf_counter()
        scores = similarity.scores(q["query"])
        timing["similarity"].append(time.perf_counter() - started)
        row = {"id": q["id"], "category": q["category"], "query": q["query"], "relevant": q["relevant"]}
        for name, rank in corpus.SYSTEMS.items():
            started = time.perf_counter()
            ranked, constraints = rank(listings, scores, q["query"])
            timing[name].append(time.perf_counter() - started)
            row[name] = {"top5": [x.title for x in ranked[:TOP_K]], **score(ranked, q)}
            if name == "after":
                row["filters"] = constraints.describe()
        rows.append(row)

    metrics = lambda name, chosen: mean([{k: v for k, v in r[name].items() if k != "top5"} for r in chosen])  # noqa: E731
    by_category = defaultdict(list)
    for row in rows:
        by_category[row["category"]].append(row)
    return {
        "similarity": similarity.name,
        "listings": len(listings),
        "queries": len(queries),
        "overall": {name: metrics(name, rows) for name in corpus.SYSTEMS},
        "by_category": {
            c: {"queries": len(chosen), **{name: metrics(name, chosen) for name in corpus.SYSTEMS}}
            for c, chosen in sorted(by_category.items())
        },
        "median_ms": {name: round(statistics.median(v) * 1000, 3) for name, v in timing.items()},
        "per_query": rows,
    }


def show(report: dict, name: str) -> None:
    print(f"\n{name}: {report['queries']} questions, {report['listings']} listings, similarity {report['similarity']}")
    names = ["recall@3", "recall@5", "mrr@5", "precision@5", "violations@5", "empty_when_nothing_matches"]
    print(f"{'':<16}{'n':>4} " + "".join(f"{n[:12]:>14}" for n in names))
    groups = [("ALL", report["queries"], report["overall"])]
    groups += [(c, m["queries"], m) for c, m in report["by_category"].items()]
    for label, count, values in groups:
        for system in corpus.SYSTEMS:
            cells = "".join(f"{values[system].get(n, '-'):>14}" for n in names)
            print(f"{label[:9]:<10}{system:<6}{count:>4} {cells}")
    print("median ms:", report["median_ms"])
    for row in report["per_query"]:
        after = row["after"]
        if after.get("recall@5", 1) < 1 or after.get("empty_when_nothing_matches", 1) < 1 or after.get("violations@5"):
            print(f"  CHECK {row['id']} {row['query']!r} filters={row['filters']} top={after['top5'][:3]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--similarity", choices=sorted(corpus.SIMILARITIES), default="minilm")
    parser.add_argument("--set", choices=[*SETS, "all"], default="all")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)

    listings = corpus.load_listings()
    similarity = corpus.SIMILARITIES[args.similarity](listings)
    for name in SETS if args.set == "all" else [args.set]:
        report = evaluate(similarity, listings, corpus.load_jsonl(SETS[name]))
        report["questions_sha256"] = corpus.digest(SETS[name].read_text(encoding="utf-8"))
        show(report, name)
        if not args.no_write:
            RESULTS.mkdir(exist_ok=True)
            path = Path(RESULTS / f"retrieval-{args.similarity}-{name}.json")
            path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
