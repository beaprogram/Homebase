from unittest.mock import MagicMock, patch

import psycopg2
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.retrieval import RetrievalUnavailable, retrieve_listings


def connection(**cursor_behaviour):
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.configure_mock(**cursor_behaviour)
    # A MagicMock context manager must not swallow exceptions.
    conn.cursor.return_value.__exit__.return_value = False
    return conn, cursor


def test_rows_become_listings_and_the_connection_is_closed():
    conn, cursor = connection(**{"fetchall.return_value": [(7, "Loft", "Downtown", 2500, "RENTAL", "Bright")]})
    with patch("app.services.retrieval.psycopg2.connect", return_value=conn):
        listings = retrieve_listings([0.5, -0.25], top_k=3)

    assert [(listing.id, listing.price) for listing in listings] == [(7, 2500.0)]
    assert cursor.execute.call_args.args[1] == ("[0.5,-0.25]", 3)
    conn.close.assert_called_once()


def test_a_failed_search_never_returns_unranked_listings():
    conn, cursor = connection(**{"execute.side_effect": psycopg2.errors.UndefinedObject('type "vector" does not exist')})
    with patch("app.services.retrieval.psycopg2.connect", return_value=conn):
        with pytest.raises(RetrievalUnavailable):
            retrieve_listings([0.1], top_k=3)

    assert cursor.execute.call_count == 1
    conn.close.assert_called_once()


@pytest.mark.asyncio
async def test_ask_reports_unavailable_without_calling_the_model_or_leaking_the_cause():
    cause = psycopg2.OperationalError('could not translate host name "private-db-host"')
    with patch("app.routers.ask.embed_text", return_value=[0.0] * 384), \
         patch("app.services.retrieval.psycopg2.connect", side_effect=cause), \
         patch("app.routers.ask.ask_claude") as ask_claude:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/ask", json={"query": "lofts downtown"})

    assert response.status_code == 503
    assert "private-db-host" not in response.text
    ask_claude.assert_not_called()


@pytest.mark.asyncio
async def test_ask_without_matches_does_not_call_the_model():
    with patch("app.routers.ask.embed_text", return_value=[0.0] * 384), \
         patch("app.routers.ask.retrieve_listings", return_value=[]), \
         patch("app.routers.ask.ask_claude") as ask_claude:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/ask", json={"query": "lofts downtown"})

    assert response.status_code == 200
    assert response.json()["listings"] == []
    ask_claude.assert_not_called()
