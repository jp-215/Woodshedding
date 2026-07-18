"""Canonical relational store.

Railway: set DATABASE_URL (or the contract's MOTHS_DB_URL alias) to the
Railway Postgres URL. Locally (and in throwaway containers) it falls back
to SQLite at data/woodshed.db. Moss holds the searchable text; this DB is
the source of truth for structured payloads (masters, videos, scrape jobs).
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

DATA_DIR = Path(os.getenv("WOODSHED_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _database_url() -> str:
    url = os.getenv("DATABASE_URL") or os.getenv("MOTHS_DB_URL")
    if not url:
        return f"sqlite:///{DATA_DIR / 'woodshed.db'}"
    # Railway hands out postgres:// / postgresql:// URLs; SQLAlchemy needs
    # the psycopg3 driver spelled out.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


engine = create_engine(_database_url(), future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


class MasterRow(Base):
    __tablename__ = "masters"

    slug: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    instrument: Mapped[str] = mapped_column(String(64))
    era: Mapped[str] = mapped_column(String(64))
    tagline: Mapped[str] = mapped_column(Text)
    hero_image: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON)  # full Master contract payload


class VideoRow(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(128), default="")
    thumbnail: Mapped[str] = mapped_column(Text, default="")
    duration: Mapped[int] = mapped_column(Integer, default=0)
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[str] = mapped_column(String(32), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    transcript_excerpt: Mapped[str] = mapped_column(Text, default="")
    master_slug: Mapped[str] = mapped_column(String(64), default="", index=True)
    rank: Mapped[int] = mapped_column(Integer, default=100)  # trending order
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # transcript, chapters


class ScrapeJobRow(Base):
    __tablename__ = "scrape_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target: Mapped[str] = mapped_column(String(64))
    query: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


def init_db() -> None:
    Base.metadata.create_all(engine)


def load_seed(filename: str):
    path = Path(__file__).resolve().parent / "data" / filename
    with open(path, encoding="utf-8") as f:
        return json.load(f)
