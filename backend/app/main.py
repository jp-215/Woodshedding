"""Woodshedding backend — real-time pitch detection & transposition.

Run with:  uvicorn app.main:app --reload --port 8000
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes, websocket

app = FastAPI(
    title="Woodshedding",
    description="Real-time pitch detection (YIN) and transposition backend",
    version="0.1.0",
)

# Hackathon: allow any origin (Lovable preview domains vary).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes.router)
app.include_router(websocket.router)
