from typing import Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)


class ListingResult(BaseModel):
    id: int
    title: str
    neighbourhood: str | None = None
    price: float | None = None
    type: str | None = None
    description: str | None = None
    bedrooms: int | None = None
    bathrooms: float | None = None
    sqft: int | None = None
    address: str | None = None


class AskResponse(BaseModel):
    answer: str
    listings: list[ListingResult]
    query_time_ms: float
    # Ids of the retrieved listings that the answer rests on.
    citations: list[int] = []
    # What was read from the question and applied as a filter, such as "under $1,700".
    filters: list[str] = []
    # "live": answered now by the model. "cached": a demo answer generated ahead of time, shown with
    # listings retrieved now. "rules": written without a model, because there is no key, the model failed,
    # its answer did not pass the checks, or nothing matched. "unavailable": the demo cannot answer it.
    answer_source: Literal["live", "cached", "rules", "unavailable"] = "live"
    note: str | None = None


class ExamplesResponse(BaseModel):
    demo_mode: bool
    questions: list[str]
