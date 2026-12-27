import pytest

from app.models.schemas import ListingResult
from app.services.constraints import parse

PLACES = ["Annex", "Beaches", "Downtown", "East York", "Leaside", "North York", "Scarborough", "Yorkville"]


@pytest.mark.parametrize("question,expected", [
    ("rentals under $1,700 a month", ["for rent", "under $1,700"]),
    ("condos up to 650k", ["for sale", "at most $650,000"]),
    ("homes for sale over 1.5 million", ["for sale", "over $1,500,000"]),
    ("rent between $1,800 and $2,000", ["for rent", "at least $1,800", "at most $2,000"]),
    ("$1,800-$2,000 a month", ["for rent", "at least $1,800", "at most $2,000"]),
    ("no more than $2500 per month", ["for rent", "at most $2,500"]),
    ("2-bedroom rentals", ["for rent", "2 bedrooms"]),
    ("at least three bedrooms", ["at least 3 bedrooms"]),
    ("3+ beds", ["at least 3 bedrooms"]),
    ("a studio", ["studio"]),
    ("two bathrooms or more", ["at least 2 bathrooms"]),
    ("over 900 sq ft", ["over 900 sq ft"]),
    ("something in North York", ["in North York"]),
    ("Leaside or the Annex", ["in Annex or Leaside"]),
    ("anywhere but not in Scarborough", ["not in Scarborough"]),
    ("apartments in Vancouver", ["in Vancouver"]),
])
def test_constraints_that_are_read(question, expected):
    assert parse(question, PLACES).describe() == expected


@pytest.mark.parametrize("question", [
    "near Leaside",                     # near is not in
    "a loft with 12-ft ceilings",
    "88 Blue Jays Way",
    "walk to the beach",                # not the neighbourhood Beaches
    "within 5 minutes of the subway",
    "Why is it only $500,000?",         # a claim, not a limit
    "What are the monthly condo fees?",
    "homes in Toronto",
    "the 1BR or the 3BR",               # two sizes named, so no single limit fits
])
def test_text_that_is_not_a_constraint(question):
    assert parse(question, PLACES).describe() == []


def test_superlatives_choose_the_order():
    assert parse("the cheapest rental", PLACES).order == ("price", "ASC")
    assert parse("largest home for sale", PLACES).order == ("sqft", "DESC")
    assert parse("which is cheaper, A or B", PLACES).order is None


def test_missing_values_never_satisfy_a_limit():
    listing = ListingResult(id=1, title="No price", type="RENTAL")
    assert not parse("rentals under $5,000", PLACES).matches(listing)
    assert parse("rentals", PLACES).matches(listing)


def test_a_place_without_listings_matches_nothing():
    constraints = parse("apartments in Vancouver", PLACES)
    assert constraints.sql() == ("FALSE", [])
    assert not constraints.matches(ListingResult(id=1, title="x", neighbourhood="Annex"))
