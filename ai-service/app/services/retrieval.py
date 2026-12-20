import logging
from contextlib import closing

import psycopg2

from ..config import settings
from ..models.schemas import ListingResult

logger = logging.getLogger(__name__)


class RetrievalUnavailable(Exception):
    """The listings could not be searched, so a question cannot be answered from them."""


def retrieve_listings(embedding: list[float], top_k: int = 5) -> list[ListingResult]:
    """The listings nearest to the embedding, closest first.

    There is deliberately no unranked fallback. Listings that were not matched to the question would
    reach the model as if they were evidence, and the answer would cite them.
    """
    vector_str = "[" + ",".join(str(v) for v in embedding) + "]"
    try:
        with closing(psycopg2.connect(settings.database_url, connect_timeout=10)) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, title, neighbourhood, price, type, description
                FROM listings
                WHERE embedding IS NOT NULL
                ORDER BY embedding::vector <=> %s::vector
                LIMIT %s
                """,
                (vector_str, top_k),
            )
            rows = cur.fetchall()
    except psycopg2.Error as error:
        # The cause belongs in the log, not in the response: it can name hosts and users.
        logger.exception("Listing retrieval failed")
        raise RetrievalUnavailable from error

    return [
        ListingResult(
            id=row[0],
            title=row[1],
            neighbourhood=row[2],
            price=float(row[3]) if row[3] is not None else None,
            type=row[4],
            description=row[5],
        )
        for row in rows
    ]
