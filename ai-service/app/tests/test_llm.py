"""Checks on model replies. Every reply here is written by hand. None is output of a real model."""

import json
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.models.schemas import ListingResult
from app.services import llm
from app.services.constraints import Constraints

LISTINGS = [
    ListingResult(id=4, title="Annex 1BR", neighbourhood="Annex", price=1850, type="RENTAL", bedrooms=1, bathrooms=1, sqft=600, description="Hardwood floors."),
    ListingResult(id=9, title="Midtown Studio", neighbourhood="Midtown", price=1600, type="RENTAL", bedrooms=0, bathrooms=1, sqft=440),
]
QUESTION = "How much cheaper is the studio?"


def reply(answer="The Midtown Studio is $250 a month cheaper.", citations=(4, 9), answerable=True):
    return json.dumps({"answerable": answerable, "answer": answer, "citations": list(citations)})


class Client:
    """Returns the prepared replies in turn, or raises them."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(json.loads(json.dumps(request)))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=item)], stop_reason="end_turn")


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(llm.settings, "anthropic_api_key", "not-a-real-key")

    def use(*replies):
        client = Client(*replies)
        monkeypatch.setattr(llm, "_client", lambda: client)
        return client

    return use


def test_the_model_sees_the_structured_attributes():
    text = llm.describe_listings(LISTINGS)

    assert "[id 9] Midtown Studio" in text
    assert "Bedrooms: 0 (studio)" in text and "Bathrooms: 1" in text
    assert "Size: 440 sq ft" in text and "Price: $1,600 a month" in text


def test_a_valid_answer_is_returned_with_its_citations(model):
    client = model(reply())
    answer = llm.answer_question(QUESTION, LISTINGS, Constraints())

    assert (answer.text, answer.citations, answer.source) == ("The Midtown Studio is $250 a month cheaper.", [4, 9], "live")
    assert len(client.requests) == 1


def test_insufficient_evidence_is_a_valid_answer(model):
    model(reply("The listings do not say whether smoking is allowed.", (), False))
    answer = llm.answer_question("Is smoking allowed?", LISTINGS, Constraints())

    assert answer.answerable is False and answer.source == "live"


@pytest.mark.parametrize("bad", [
    "The studio is cheaper.",                                        # not JSON
    '{"answerable": true, "answer": "The stu',                       # cut off
    '{"answerable": true, "answer": "It is cheaper."}',              # a field is missing
    reply(citations=(4, 77)),                                        # a listing that was not retrieved
    reply(citations=()),                                             # an answer without evidence
    reply("The Midtown Studio is $1,475 a month."),                  # an invented price
])
def test_a_bad_reply_gets_one_correction_and_is_then_withheld(model, bad):
    client = model(bad, bad)
    answer = llm.answer_question(QUESTION, LISTINGS, Constraints())

    assert len(client.requests) == 2
    # The correction is a complete new request, not an edited conversation.
    [message] = client.requests[1]["messages"]
    assert message["role"] == "user" and QUESTION in message["content"]
    assert message["content"].endswith("Reply with only the corrected JSON object.")
    assert answer.source == "rules" and answer.note == llm.REFUSED
    assert "1,475" not in answer.text


def test_a_corrected_reply_is_used(model):
    model("Sorry!", reply())
    assert llm.answer_question(QUESTION, LISTINGS, Constraints()).source == "live"


REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize("failure", [
    anthropic.APITimeoutError(REQUEST),
    anthropic.APIConnectionError(request=REQUEST),
    anthropic.RateLimitError("secret detail", response=httpx.Response(429, request=REQUEST), body=None),
    anthropic.InternalServerError("secret detail", response=httpx.Response(500, request=REQUEST), body=None),
    anthropic.AuthenticationError("secret detail", response=httpx.Response(401, request=REQUEST), body=None),
])
def test_provider_failures_still_give_the_listings(model, caplog, failure):
    model(failure)
    answer = llm.answer_question(QUESTION, LISTINGS, Constraints(type="RENTAL"))

    assert answer.source == "rules" and answer.note == llm.MODEL_DOWN
    assert answer.text == "Listings that match for rent: Annex 1BR, $1,850 a month; Midtown Studio, $1,600 a month."
    assert "secret detail" not in caplog.text


def test_the_client_has_a_timeout_and_bounded_retries(monkeypatch):
    monkeypatch.setattr(llm.settings, "anthropic_api_key", "not-a-real-key")
    client = llm._client()
    assert client.timeout == llm.settings.llm_timeout_seconds and client.max_retries == 1


def test_no_key_and_no_listings_never_create_a_client(monkeypatch):
    monkeypatch.setattr(llm, "_client", lambda: pytest.fail("a client was created"))
    monkeypatch.setattr(llm.settings, "anthropic_api_key", "")

    assert llm.answer_question(QUESTION, LISTINGS, Constraints()).note == llm.NO_KEY
    assert llm.answer_question(QUESTION, [], Constraints(type="SALE")).text == "No listing matches: for sale."


@pytest.mark.parametrize("answer,question,unsupported", [
    ("It is $1,850 a month.", "", []),
    ("The difference is $250.", "", []),
    ("A year costs $22,200.", "What does a year cost?", []),
    ("Six months cost $9,600.", "What do six months cost?", []),
    ("That is about $3.08 per square foot.", "", []),
    ("1. Annex 1BR\n2. Midtown Studio", "", []),
    ("Both 2 listings are for rent.", "", []),
    ("It was built in 1998.", "", [1998.0]),
    ("Fees are $412 a month.", "", [412.0]),
])
def test_numbers_must_come_from_the_listings_or_follow_from_them(answer, question, unsupported):
    assert llm.unsupported_numbers(answer, question, LISTINGS) == unsupported


def test_rules_never_say_that_a_home_for_sale_matches_a_search_for_rent():
    home = ListingResult(id=3, title="Leaside House", neighbourhood="Leaside", price=900_000, type="SALE", bathrooms=2, sqft=1500)
    answer = llm.rules_answer([home], Constraints(type="RENTAL"))

    assert answer.text == "No listing matches: for rent. You named Leaside House, for sale at $900,000, 1,500 sq ft, 2 bathrooms."
    assert answer.answerable is False


def test_rules_give_the_details_of_a_single_match():
    answer = llm.rules_answer(LISTINGS[:1], Constraints(neighbourhoods=("Annex",)))
    assert answer.text == "The one listing that matches in Annex: Annex 1BR, for rent at $1,850 a month, 600 sq ft, 1 bathroom. Hardwood floors."
