"""Idempotent startup seeding: JSON seed files -> relational DB + Moss."""

import logging

from sqlalchemy import select

from app.db import MasterRow, SessionLocal, VideoRow, init_db, load_seed
from app.services.moss_store import build_seed_docs, vector_store

logger = logging.getLogger(__name__)


def seed_database() -> None:
    """Create tables and load seed rows if the DB is empty (idempotent)."""
    init_db()
    masters = load_seed("masters_seed.json")
    videos = load_seed("videos_seed.json")

    with SessionLocal() as session:
        have_masters = {row for (row,) in session.execute(select(MasterRow.slug))}
        for m in masters:
            if m["slug"] in have_masters:
                continue
            session.add(
                MasterRow(
                    slug=m["slug"],
                    name=m["name"],
                    instrument=m["instrument"],
                    era=m["era"],
                    tagline=m["tagline"],
                    hero_image=m.get("hero_image", ""),
                    data=m,
                )
            )
        have_videos = {row for (row,) in session.execute(select(VideoRow.id))}
        for v in videos:
            if v["id"] in have_videos:
                continue
            session.add(
                VideoRow(
                    id=v["id"],
                    title=v["title"],
                    channel=v.get("channel", ""),
                    thumbnail=v.get("thumbnail", ""),
                    duration=v.get("duration", 0),
                    url=v["url"],
                    published_at=v.get("published_at", ""),
                    tags=v.get("tags", []),
                    transcript_excerpt=v.get("transcript_excerpt", ""),
                    master_slug=v.get("master_slug", ""),
                    rank=v.get("rank", 100),
                )
            )
        session.commit()
    logger.info("DB seeded: %d masters, %d videos available", len(masters), len(videos))


async def seed_vector_store() -> None:
    """Pick the Moss driver and make sure all collections exist and are loaded."""
    masters = load_seed("masters_seed.json")
    lessons = load_seed("lessons_seed.json")
    await vector_store.startup(build_seed_docs(masters, lessons))
    logger.info("Vector store ready (driver=%s)", vector_store.name)
