"""The seeded listings, the retrievers and the labelled constraints that both evaluations share."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

from app.models.schemas import ListingResult
from app.services.constraints import Constraints, parse

HERE = Path(__file__).resolve().parent
SEED_SQL = HERE.parents[1] / "backend" / "src" / "main" / "resources" / "db" / "migration" / "V2__seed_listings.sql"
MODEL = "all-MiniLM-L6-v2"

_NUM = r"([\d.]+)(?:::\w+)?"
_ROW = re.compile(
    r"\(\s*'((?:[^']|'')*)','((?:[^']|'')*)','((?:[^']|'')*)','((?:[^']|'')*)',"
    + ",".join([_NUM] * 4) + r",'(RENTAL|SALE)'"
)


def load_listings(path: Path = SEED_SQL) -> list[ListingResult]:
    """The seeded listings, in seed order, with the ids a new database gives them."""
    listings = []
    for number, row in enumerate(_ROW.findall(path.read_text(encoding="utf-8")), 1):
        title, description, address, area, price, beds, baths, sqft, kind = (v.replace("''", "'") for v in row)
        listings.append(ListingResult(
            id=number, title=title, description=description, address=address, neighbourhood=area, price=float(price),
            bedrooms=int(beds), bathrooms=float(baths), sqft=int(sqft), type=kind,
        ))
    return listings


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def embedded_text(listing: ListingResult) -> str:
    """The text that data/ingestion/seed_embeddings.py embeds for a listing."""
    return f"{listing.title} {listing.description or ''} {listing.neighbourhood or ''}".strip()


# ---------------------------------------------------------------- similarity

_STOP = set(
    "a an and any are as at be by can do does for from has have how i in is it me most much my need of on or "
    "per than that the these this to what when which who why will with would you there come comes".split()
)


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower().replace(",", "")) if w not in _STOP]


class Bm25:
    """Plain word matching over the text the service embeds. Needs no model download."""

    name = "bm25"

    def __init__(self, listings: list[ListingResult]):
        self.docs = [Counter(words(embedded_text(x))) for x in listings]
        self.average = sum(sum(d.values()) for d in self.docs) / len(self.docs)
        df = Counter(w for d in self.docs for w in d)
        self.idf = {w: math.log(1 + (len(self.docs) - n + 0.5) / (n + 0.5)) for w, n in df.items()}

    def scores(self, query: str) -> list[float]:
        k1, b = 1.5, 0.75
        return [
            sum(
                self.idf[w] * d[w] * (k1 + 1) / (d[w] + k1 * (1 - b + b * sum(d.values()) / self.average))
                for w in set(words(query))
                if w in d
            )
            for d in self.docs
        ]


class MiniLm:
    """The service's own embedding model. The vectors are normalised, so the dot product is the cosine."""

    name = "minilm"

    def __init__(self, listings: list[ListingResult]):
        from app.services.embedding import embed_text

        self.embed = embed_text
        self.vectors = [embed_text(embedded_text(x)) for x in listings]

    def scores(self, query: str) -> list[float]:
        q = self.embed(query)
        return [sum(a * b for a, b in zip(q, v)) for v in self.vectors]


SIMILARITIES = {"bm25": Bm25, "minilm": MiniLm}


# ---------------------------------------------------------------- the two systems under comparison


def rank_unfiltered(listings, scores, _question=None) -> tuple[list[ListingResult], Constraints]:
    """What the service did before: similarity only."""
    order = sorted(range(len(listings)), key=lambda i: (-scores[i], i))
    return [listings[i] for i in order], Constraints()


def rank_filtered(listings, scores, question: str) -> tuple[list[ListingResult], Constraints]:
    """What app/services/retrieval.py does in SQL. app/tests/test_retrieval_postgres.py holds the two together."""
    constraints = parse(question, [x.neighbourhood for x in listings if x.neighbourhood])
    named = [x.title.lower() in question.lower() for x in listings]

    def key(i: int):
        first = 0.0
        if constraints.order:
            column, direction = constraints.order
            first = getattr(listings[i], column) * (1 if direction == "ASC" else -1)
        return (not named[i], first, -scores[i], i)

    kept = [i for i in range(len(listings)) if named[i] or constraints.matches(listings[i])]
    return [listings[i] for i in sorted(kept, key=key)], constraints


SYSTEMS = {"before": rank_unfiltered, "after": rank_filtered}


# ---------------------------------------------------------------- labels


def satisfies(listing: ListingResult, where: dict) -> bool:
    """Whether a listing meets the constraints written in a label. It shares no code with the parser it judges."""
    price, beds, baths = listing.price, listing.bedrooms, listing.bathrooms
    tests = {
        "type": lambda v: listing.type == v,
        "price_lt": lambda v: price < v,
        "price_max": lambda v: price <= v,
        "price_min": lambda v: price >= v,
        "bedrooms": lambda v: beds == v,
        "bedrooms_min": lambda v: beds >= v,
        "bathrooms": lambda v: baths == v,
        "bathrooms_min": lambda v: baths >= v,
        "sqft_min": lambda v: listing.sqft >= v,
        "neighbourhoods": lambda v: listing.neighbourhood in v,
        "neighbourhoods_not": lambda v: listing.neighbourhood not in v,
    }
    return all(tests[name](value) for name, value in where.items())
