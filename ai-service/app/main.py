from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .routers.ask import router as ask_router
from .services import demo


@asynccontextmanager
async def lifespan(_: FastAPI):
    # In demo mode a missing or malformed answers file is a deployment error: fail at startup, so
    # the platform's health check catches it, rather than on a visitor's first question.
    if settings.demo_mode:
        demo.load(demo.resolve_path(settings.demo_answers_path))
    yield


app = FastAPI(
    title="HomeBase AI Service",
    description="RAG-backed natural language Q&A over Toronto housing listings",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ask_router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
