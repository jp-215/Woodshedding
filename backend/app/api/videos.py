"""B. Videos tab — Bright Data-driven feed (seed-backed until the key lands)."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select

from app.db import ScrapeJobRow, SessionLocal, VideoRow
from app.services import brightdata

router = APIRouter()

PAGE_SIZE = 12


def _item(v: VideoRow) -> dict:
    return {
        "id": v.id,
        "title": v.title,
        "channel": v.channel,
        "thumbnail": v.thumbnail,
        "duration": v.duration,
        "url": v.url,
        "published_at": v.published_at,
        "tags": v.tags,
        "transcript_excerpt": v.transcript_excerpt,
        "master_slug": v.master_slug or None,
    }


@router.get("/api/videos")
def list_videos(
    query: Optional[str] = None,
    artist: Optional[str] = None,
    topic: Optional[str] = None,
    cursor: int = Query(default=0, ge=0),
):
    stmt = select(VideoRow).order_by(VideoRow.rank)
    if query:
        like = f"%{query.lower()}%"
        stmt = stmt.where(
            or_(
                VideoRow.title.ilike(like),
                VideoRow.transcript_excerpt.ilike(like),
                VideoRow.master_slug.ilike(like.replace(" ", "-")),
            )
        )
    if artist:
        stmt = stmt.where(VideoRow.master_slug == artist)
    with SessionLocal() as session:
        rows = session.execute(stmt).scalars().all()
    # topic filters on the JSON tags client-side of the DB (portable across
    # SQLite and Postgres without JSON-operator dialect differences)
    if topic:
        rows = [r for r in rows if topic.lower() in [t.lower() for t in (r.tags or [])]]
    page = rows[cursor : cursor + PAGE_SIZE]
    next_cursor = cursor + PAGE_SIZE if cursor + PAGE_SIZE < len(rows) else None
    return {"items": [_item(v) for v in page], "next_cursor": next_cursor}


@router.get("/api/videos/trending")
def trending_videos(instrument: Optional[str] = None, limit: int = Query(default=10, ge=1, le=50)):
    with SessionLocal() as session:
        rows = session.execute(select(VideoRow).order_by(VideoRow.rank)).scalars().all()
    if instrument:
        wanted = instrument.lower().replace("_", " ")
        rows = [
            r
            for r in rows
            if any(wanted in t.lower() for t in (r.tags or []))
            or wanted in (r.title or "").lower()
        ]
    return {"items": [_item(v) for v in rows[:limit]]}


@router.get("/api/videos/{video_id}")
def get_video(video_id: str):
    with SessionLocal() as session:
        row = session.get(VideoRow, video_id)
    if row is None:
        raise HTTPException(404, f"unknown video: {video_id}")
    detail = _item(row)
    detail["transcript"] = row.data.get("transcript", "")
    detail["chapters"] = row.data.get("chapters", [])
    return detail


@router.post("/api/videos/refresh")
async def refresh_videos(query: str = "jazz saxophone lesson"):
    """Trigger a Bright Data scrape job for fresh video content."""
    with SessionLocal() as session:
        job = ScrapeJobRow(
            target="youtube",
            query=query,
            status="queued" if brightdata.is_configured() else "pending_no_key",
            detail="" if brightdata.is_configured() else "BRIGHT_DATA env var not set",
        )
        session.add(job)
        session.commit()
        job_id = job.id
    if brightdata.is_configured():
        try:
            result = await brightdata.fetch("youtube", query)
            _mark_job(job_id, "fetched", f"unlocker returned {len(str(result))} bytes")
        except Exception as exc:  # keep the endpoint non-fatal for the demo
            _mark_job(job_id, "error", str(exc)[:500])
    return {"job_id": job_id, "status": _job_status(job_id)}


def _mark_job(job_id: int, status: str, detail: str) -> None:
    with SessionLocal() as session:
        job = session.get(ScrapeJobRow, job_id)
        if job:
            job.status = status
            job.detail = detail
            session.commit()


def _job_status(job_id: int) -> str:
    with SessionLocal() as session:
        job = session.get(ScrapeJobRow, job_id)
    return job.status if job else "unknown"
