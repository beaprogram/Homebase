"""Hard constraints in a housing question: price, bedrooms, bathrooms, size, neighbourhood, rent or buy.

An embedding places "under $1,700" near other texts about money, not near listings that cost less than
$1,700. So these limits are read from the question with fixed rules, applied as a SQL filter, and only
the listings that pass are ranked by meaning. No model is involved, so the same question always gives
the same filter, and the filter is shown to the user.

Only what the listings table stores becomes a filter. "House", "condo" and "with parking" do not: there
is no column for them, so they stay part of the ranking. "Near X" does not either, because it does not
mean "in X".
"""

from __future__ import annotations

import operator
import re
from dataclasses import dataclass
from decimal import Decimal

_OPERATORS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "=": operator.eq}
_LABELS = {"<": "under", "<=": "at most", ">": "over", ">=": "at least", "=": ""}


@dataclass(frozen=True)
class Limit:
    column: str  # price, bedrooms, bathrooms or sqft
    op: str
    value: float

    def describe(self) -> str:
        if self.column == "price":
            text = f"${self.value:,.0f}"
        elif self.column == "bedrooms" and self.op == "=" and self.value == 0:
            return "studio"
        else:
            unit = {"bedrooms": "bedroom", "bathrooms": "bathroom", "sqft": "sq ft"}[self.column]
            text = f"{self.value:,g} {unit}" + ("s" if unit != "sq ft" and self.value != 1 else "")
        return f"{_LABELS[self.op]} {text}".strip()


@dataclass(frozen=True)
class Constraints:
    type: str | None = None  # RENTAL or SALE
    neighbourhoods: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    limits: tuple[Limit, ...] = ()
    order: tuple[str, str] | None = None  # ("price", "ASC") for "the cheapest"
    elsewhere: tuple[str, ...] = ()  # places without listings: "in Vancouver" must not match anything

    def __bool__(self) -> bool:
        return bool(self.type or self.neighbourhoods or self.excluded or self.limits or self.elsewhere)

    def matches(self, listing) -> bool:
        """The same rule as sql(), for a listing in memory. A test holds the two together."""
        if self.elsewhere:
            return False
        if self.type and listing.type != self.type:
            return False
        if self.neighbourhoods and listing.neighbourhood not in self.neighbourhoods:
            return False
        if self.excluded and listing.neighbourhood in self.excluded:
            return False
        for limit in self.limits:
            value = getattr(listing, limit.column)
            if value is None or not _OPERATORS[limit.op](float(value), limit.value):
                return False
        return True

    def sql(self) -> tuple[str, list]:
        """A condition with placeholders. Column names and operators come from this file, never from the user."""
        if self.elsewhere:
            return "FALSE", []
        parts, params = [], []
        if self.type:
            parts.append("type = %s")
            params.append(self.type)
        if self.neighbourhoods:
            parts.append("neighbourhood = ANY(%s)")
            params.append(list(self.neighbourhoods))
        if self.excluded:
            parts.append("NOT (neighbourhood = ANY(%s))")
            params.append(list(self.excluded))
        for limit in self.limits:
            parts.append(f"{limit.column} {limit.op} %s")
            params.append(Decimal(str(limit.value)))
        return " AND ".join(parts) or "TRUE", params

    def describe(self) -> list[str]:
        """What was understood, in words, for the user and for the model."""
        out = [{"RENTAL": "for rent", "SALE": "for sale"}[self.type]] if self.type else []
        if self.neighbourhoods or self.elsewhere:
            out.append("in " + " or ".join(self.neighbourhoods + self.elsewhere))
        if self.excluded:
            out.append("not in " + " or ".join(self.excluded))
        return out + [limit.describe() for limit in self.limits]


# ---------------------------------------------------------------- reading a question

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_COUNT = r"(?P<n>\d+(?:\.\d)?|one|two|three|four|five|six)"
_DIGITS = r"(?P<{0}>\d[\d,]*(?:\.\d+)?)\s?(?P<{0}u>k|m|million|thousand)?\b(?!\s*(?:bed|bath|br\b|sq|minute|min\b|km|block|year|month\b|%))"
_AMOUNT = r"\$?\s?" + _DIGITS

_LOWER = r"less than|cheaper than|lower than|under|below|beneath"
_AT_MOST = r"up to|at most|no more than|not more than|maximum(?: of)?|max(?: of)?|within"
_HIGHER = r"more than|greater than|over|above|exceeding"
_AT_LEAST = r"at least|no less than|minimum(?: of)?|min(?: of)?|starting (?:at|from)|from"
_WHICH_OP = [(_AT_MOST, "<="), (_AT_LEAST, ">="), (_LOWER, "<"), (_HIGHER, ">")]
_BOUND = f"(?P<bound>{'|'.join(words for words, _ in _WHICH_OP)})"

_BETWEEN = re.compile(
    rf"\b(?:between|from)\s+{_AMOUNT.format('lo')}\s*(?:and|to|-|–)\s*{_AMOUNT.format('hi')}", re.I
)
_RANGE = re.compile(rf"\$\s?{_DIGITS.format('lo')}\s*(?:-|–|to)\s*{_AMOUNT.format('hi')}", re.I)
_PRICE = re.compile(rf"\b{_BOUND}\s+{_AMOUNT.format('v')}", re.I)
_BUDGET = re.compile(rf"\bbudget\s+(?:is|of|:)?\s*(?:about\s+)?{_AMOUNT.format('v')}", re.I)
_SQFT = re.compile(
    rf"\b(?:{_BOUND}\s+)?(?P<v>\d[\d,]*)\s*\+?\s*(?:sq\.?\s*(?:ft|feet)|square\s+(?:feet|foot)|sqft)\b(?P<after>\s+or\s+(?:more|less))?", re.I
)
_ROOMS = re.compile(
    rf"\b(?:{_BOUND}\s+)?{_COUNT}(?P<plus>\s*\+)?[\s-]*(?P<or1>or\s+more\s+)?"
    r"(?P<room>bed\s?rooms?|beds?|br|bath\s?rooms?|baths?)\b(?P<or2>\s+or\s+(?:more|fewer|less))?", re.I
)
_STUDIO = re.compile(r"\bstudios?\b", re.I)
_RENT = re.compile(r"\b(?:rent|rents|renting|rental|rentals|lease|leasing)\b|(?:\bper|\ba|/)\s?(?:month|mo)\b", re.I)
_BUY = re.compile(r"\b(?:for sale|on sale|buy|buying|buyers?|purchase|purchasing|asking price)\b|\bsale\b", re.I)
_ORDER = [
    (re.compile(r"\b(?:cheapest|least expensive|lowest[- ]priced?|lowest (?:rent|price))\b", re.I), ("price", "ASC")),
    (re.compile(r"\b(?:most expensive|priciest|highest[- ]priced?|highest (?:rent|price))\b", re.I), ("price", "DESC")),
    (re.compile(r"\b(?:smallest|tiniest)\b", re.I), ("sqft", "ASC")),
    (re.compile(r"\b(?:largest|biggest|most spacious)\b", re.I), ("sqft", "DESC")),
]
_NOT_BEFORE = re.compile(r"\b(?:not|except|outside|excluding|avoid|without)(?:\s+(?:in|of|the|for|being))*\s*$", re.I)
_NEAR_BEFORE = re.compile(r"\b(?:near|close to|next to|around|by|beside)(?:\s+the)?\s*$", re.I)

_PLACE = re.compile(r"\bin\s+(?:the\s+)?(?P<place>[A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)*)")
# Capitalised words after "in" that do not name a place without listings.
_NOT_ELSEWHERE = set(
    "toronto ontario canada gta january february march april may june july august september october november "
    "december spring summer fall autumn winter english french canadian cad i".split()
)

# Above this a price can only be a purchase; below the floor it is not a price in this market at all.
_SALE_FLOOR = 50_000
_PRICE_FLOOR = 300


def _amount(digits: str, unit: str | None) -> float:
    scale = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get((unit or "").lower(), 1)
    return float(digits.replace(",", "")) * scale


def _op(bound: str | None, default: str) -> str:
    if not bound:
        return default
    return next(op for words, op in _WHICH_OP if re.fullmatch(words, bound, re.I))


def parse(question: str, neighbourhoods: tuple[str, ...] | list[str] = ()) -> Constraints:
    """Reads the constraints a question states. What it does not recognise, it leaves to the ranking."""
    text = question
    limits: list[Limit] = []

    def consume(match: re.Match) -> None:
        # A part that has been read must not be read again: "at least 900 sq ft" is not a price.
        nonlocal text
        text = text[: match.start()] + " " * (match.end() - match.start()) + text[match.end():]

    for match in list(_SQFT.finditer(text)):
        default = {"more": ">=", "less": "<="}.get((match["after"] or "").split(" ")[-1].lower())
        if match["bound"] or default:
            limits.append(Limit("sqft", _op(match["bound"], default or ">="), _amount(match["v"], None)))
        consume(match)

    rooms: dict[str, list[Limit]] = {"bedrooms": [], "bathrooms": []}
    for match in list(_ROOMS.finditer(text)):
        column = "bathrooms" if match["room"].lower().startswith("bath") else "bedrooms"
        after = (match["or2"] or "").lower()
        default = ">=" if match["plus"] or match["or1"] or "more" in after else "<=" if after else "="
        count = match["n"].lower()
        rooms[column].append(Limit(column, _op(match["bound"], default), float(_WORDS.get(count, 0) or count)))
        consume(match)
    if _STUDIO.search(text):
        rooms["bedrooms"].append(Limit("bedrooms", "=", 0))
    for found in rooms.values():
        # "Compare the 1BR and the 2BR" names two sizes. No single limit fits, so there is none.
        if len(set(found)) == 1:
            limits.append(found[0])

    prices: list[Limit] = []
    for pattern in (_BETWEEN, _RANGE):
        if match := pattern.search(text):
            low = _amount(match["lo"], match["lou"] or (match["hiu"] if float(match["lo"].replace(",", "")) < 1000 else None))
            prices += [Limit("price", ">=", low), Limit("price", "<=", _amount(match["hi"], match["hiu"]))]
            consume(match)
            break
    for match in list(_PRICE.finditer(text)):
        prices.append(Limit("price", _op(match["bound"], "<="), _amount(match["v"], match["vu"])))
        consume(match)
    if not prices and (match := _BUDGET.search(text)):
        prices.append(Limit("price", "<=", _amount(match["v"], match["vu"])))
        consume(match)
    prices = [p for p in prices if p.value >= _PRICE_FLOOR]
    limits = prices + limits

    rent, buy = bool(_RENT.search(text)), bool(_BUY.search(text))
    kind = None if rent == buy else "RENTAL" if rent else "SALE"
    if kind is None and not rent and any(p.value >= _SALE_FLOOR for p in prices):
        kind = "SALE"

    wanted, excluded = [], []
    for name in sorted(set(neighbourhoods), key=len, reverse=True):
        for match in list(re.finditer(rf"\b{re.escape(name)}\b", text, re.I)):
            before = text[: match.start()]
            if _NOT_BEFORE.search(before):
                excluded.append(name)
            elif not _NEAR_BEFORE.search(before):
                wanted.append(name)
            consume(match)

    known = {word for name in neighbourhoods for word in name.lower().split()} | _NOT_ELSEWHERE
    elsewhere = [m["place"] for m in _PLACE.finditer(text) if neighbourhoods and not known & set(m["place"].lower().split())]
    if wanted:
        elsewhere = []  # "Leaside or Vancouver" still has an answer in Leaside

    order = next((order for pattern, order in _ORDER if pattern.search(text)), None)
    return Constraints(
        kind, tuple(sorted(set(wanted))), tuple(sorted(set(excluded))),
        tuple(dict.fromkeys(limits)),
        order, tuple(dict.fromkeys(elsewhere)),
    )


