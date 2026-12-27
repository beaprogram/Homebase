import logging
from contextlib import closing
from dataclasses import dataclass

import psycopg2

from ..config import settings
from ..models.schemas import ListingResult
from .constraints import Constraints, parse

logger = logging.getLogger(__name__)

_COLUMNS = "id, title, neighbourhood, price, type, description, bedrooms, bathrooms, sqft, address"


class RetrievalUnavailable(Exception):
    """The listings could not be searched, so a question cannot be answered from them."""


@dataclass(frozen=True)
class Retrieved:
    listings: list[ListingResult]
    constraints: Constraints


def _vector(embedding: list[float]) -> str:
    return "[" + ",".join(str(v) for v in embedding) + "]"


def _listing(row) -> ListingResult:
    number = lambda v: float(v) if v is not None else None  # noqa: E731
    return ListingResult(
        id=row[0], title=row[1], neighbourhood=row[2], price=number(row[3]), type=row[4], description=row[5],
        bedrooms=row[6], bathrooms=number(row[7]), sqft=row[8], address=row[9],
    )


def retrieve(question: str, embedding: list[float], top_k: int = 5) -> Retrieved:
    """The listings that meet the constraints in the question, closest first. It can be empty.

    A listing named by its full title is always included, even when it breaks a constraint: "What is the
    monthly rent for the Scarborough Bungalow?" needs that listing to say that it is for sale.

    There is deliberately no unranked or unfiltered fallback. Listings that do not fit the question would
    reach the model as if they were evidence, and the answer would cite them.
    """

    def search(cur) -> Retrieved:
        cur.execute("SELECT DISTINCT neighbourhood FROM listings WHERE neighbourhood IS NOT NULL")
        constraints = parse(question, [row[0] for row in cur.fetchall()])
        condition, params = constraints.sql()
        # Both parts of the ordering come from a fixed list in constraints.py.
        by = "{} {} NULLS LAST, ".format(*constraints.order) if constraints.order else ""
        cur.execute(
            f"""
            SELECT {_COLUMNS}
            FROM listings
            WHERE embedding IS NOT NULL
              AND (({condition}) OR position(lower(title) IN lower(%s)) > 0)
            ORDER BY position(lower(title) IN lower(%s)) > 0 DESC, {by}embedding::vector <=> %s::vector
            LIMIT %s
            """,
            (*params, question, question, _vector(embedding), top_k),
        )
        return Retrieved([_listing(row) for row in cur.fetchall()], constraints)

    return _run(search)


def _run(work):
    try:
        with closing(psycopg2.connect(settings.database_url, connect_timeout=10)) as conn, conn.cursor() as cur:
            return work(cur)
    except psycopg2.Error as error:
        # The cause belongs in the log, not in the response: it can name hosts and users.
        logger.exception("Listing retrieval failed")
        raise RetrievalUnavailable from error
