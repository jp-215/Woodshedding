"""A. The Greats — master profile endpoints."""

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.db import MasterRow, SessionLocal, VideoRow
from app.services.moss_store import vector_store

router = APIRouter()


@router.get("/api/greats")
def list_greats():
    with SessionLocal() as session:
        rows = session.execute(select(MasterRow)).scalars().all()
    return [
        {
            "slug": r.slug,
            "name": r.name,
            "instrument": r.instrument,
            "era": r.era,
            "hero_image": r.hero_image,
            "tagline": r.tagline,
        }
        for r in rows
    ]


def _get_master(slug: str) -> MasterRow:
    with SessionLocal() as session:
        row = session.get(MasterRow, slug)
    if row is None:
        raise HTTPException(404, f"unknown master: {slug}")
    return row


@router.get("/api/greats/{slug}")
def get_great(slug: str):
    return _get_master(slug).data


@router.get("/api/greats/{slug}/related")
async def related_greats(slug: str, limit: int = Query(default=6, ge=1, le=20)):
    master = _get_master(slug)
    query = f"{master.name} {master.instrument} {master.tagline}"
    # Over-fetch so we can drop the master itself from its own results
    hits = await vector_store.search(["masters"], query, k=limit + 1)
    related = [
        {
            "slug": h["payload"].get("slug", h["id"]),
            "name": h["title"],
            "instrument": h["payload"].get("instrument", ""),
            "era": h["payload"].get("era", ""),
            "tagline": h["payload"].get("tagline", ""),
            "score": h["score"],
        }
        for h in hits
        if h["id"] != slug
    ]
    return related[:limit]


@router.get("/api/greats/{slug}/media")
def great_media(slug: str):
    master = _get_master(slug)
    with SessionLocal() as session:
        videos = (
            session.execute(
                select(VideoRow).where(VideoRow.master_slug == slug).order_by(VideoRow.rank)
            )
            .scalars()
            .all()
        )
    return {
        "videos": [
            {
                "id": v.id,
                "title": v.title,
                "channel": v.channel,
                "thumbnail": v.thumbnail,
                "duration": v.duration,
                "url": v.url,
                "published_at": v.published_at,
                "tags": v.tags,
                "transcript_excerpt": v.transcript_excerpt,
                "master_slug": v.master_slug,
            }
            for v in videos
        ],
        "articles": master.data.get("sources", []),
        "interviews": [],
    }
