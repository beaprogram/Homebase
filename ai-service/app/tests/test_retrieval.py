from unittest.mock import MagicMock, patch

import psycopg2
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.constraints import Constraints
from app.services.retrieval import Retrieved, RetrievalUnavailable, retrieve

ROW = (7, "Loft", "Downtown", 2500, "RENTAL", "Bright", 1, 1, 640, "1 King St")


def connection(**cursor_behaviour):
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.configure_mock(**cursor_behaviour)
    # A MagicMock context manager must not swallow exceptions.
    conn.cursor.return_value.__exit__.return_value = False
    return conn, cursor


def test_constraints_become_parameters_and_the_connection_is_closed():
    conn, cursor = connection(**{"fetchall.side_effect": [[("Downtown",), ("Annex",)], [ROW]]})
    with patch("app.services.retrieval.psycopg2.connect", return_value=conn):
        found = retrieve("rentals downtown under $2,600", [0.5, -0.25], top_k=3)

    assert [(x.id, x.price, x.sqft, x.address) for x in found.listings] == [(7, 2500.0, 640, "1 King St")]
    sql, params = cursor.execute.call_args.args
    assert "type = %s AND neighbourhood = ANY(%s) AND price < %s" in sql
    assert params[:2] == ("RENTAL", ["Downtown"])
    assert params[2] == 2600 and params[-2:] == ("[0.5,-0.25]", 3)
    conn.close.assert_called_once()


def test_text_from_the_question_never_becomes_sql():
    attack = "rentals under $2,000'; DROP TABLE listings; --"
    conn, cursor = connection(**{"fetchall.side_effect": [[("Annex",)], []]})
    with patch("app.services.retrieval.psycopg2.connect", return_value=conn):
        retrieve(attack, [0.1])

    sql, params = cursor.execute.call_args.args
    assert "DROP" not in sql
    assert attack in params


def test_a_failed_search_never_returns_unranked_listings():
    conn, cursor = connection(**{"execute.side_effect": psycopg2.errors.UndefinedObject('type "vector" does not exist')})
    with patch("app.services.retrieval.psycopg2.connect", return_value=conn):
        with pytest.raises(RetrievalUnavailable):
            retrieve("lofts", [0.1], top_k=3)

    assert cursor.execute.call_count == 1
    conn.close.assert_called_once()


async def ask(query):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.post("/ask", json={"query": query})


@pytest.mark.asyncio
async def test_ask_reports_unavailable_without_calling_the_model_or_leaking_the_cause():
    cause = psycopg2.OperationalError('could not translate host name "private-db-host"')
    with patch("app.routers.ask.embed_text", return_value=[0.0] * 384), \
         patch("app.services.retrieval.psycopg2.connect", side_effect=cause), \
         patch("app.routers.ask.answer_question") as answer_question:
        response = await ask("lofts downtown")

    assert response.status_code == 503
    assert "private-db-host" not in response.text
    answer_question.assert_not_called()


@pytest.mark.asyncio
async def test_ask_without_matches_says_what_was_searched_and_does_not_call_the_model():
    nothing = Retrieved([], Constraints(type="RENTAL", neighbourhoods=("Annex",)))
    with patch("app.routers.ask.embed_text", return_value=[0.0] * 384), \
         patch("app.routers.ask.retrieve", return_value=nothing), \
         patch("app.services.llm._client") as client:
        response = await ask("rentals in the Annex")

    data = response.json()
    assert response.status_code == 200
    assert data["listings"] == [] and data["citations"] == []
    assert data["answer"] == "No listing matches: for rent, in Annex."
    assert data["filters"] == ["for rent", "in Annex"]
    client.assert_not_called()
