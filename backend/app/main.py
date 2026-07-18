"""Woodshedding backend — real-time pitch detection, transposition, and the
story-driven "spice" layer (Moss semantic search, RAG coach, greats, videos).

Run with:  uvicorn app.main:app --reload --port 8000
"""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()  # before any service reads env (Moss creds, AI keys, ...)

from app.api import coach, greats, routes, scrape, search, videos, websocket  # noqa: E402
from app.seed import seed_database, seed_vector_store  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_database()
    await seed_vector_store()
    yield


app = FastAPI(
    title="Woodshedding",
    description="Real-time pitch detection (YIN), transposition, Moss-powered "
    "semantic search, and a streaming RAG coach",
    version="0.2.0",
    lifespan=lifespan,
)

# CORS_ORIGINS: comma-separated allowlist (preview + published frontend URLs).
# Default remains permissive for hackathon speed.
_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes.router)
app.include_router(search.router)
app.include_router(coach.router)
app.include_router(greats.router)
app.include_router(videos.router)
app.include_router(scrape.router)
app.include_router(websocket.router)
