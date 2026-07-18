"""G. Scraping control (minimal) + signed Bright Data webhook.

The webhook verifies X-Signature = HMAC-SHA256(raw body, SIGNING_SECRET)
(hex digest). Ingested video records land in the DB and in Moss so they
become searchable immediately.
"""

import hashlib
import hmac
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.db import ScrapeJobRow, SessionLocal, VideoRow
from app.services import brightdata
from app.services.moss_store import vector_store

logger = logging.getLogger(__name__)
router = APIRouter()


class EnqueueRequest(BaseModel):
    target: str  # wikipedia | youtube | allaboutjazz | google
    query: str


@router.post("/api/scrape/enqueue")
async def enqueue(request: EnqueueRequest):
    if request.target not in brightdata.TARGET_URLS:
        raise HTTPException(422, f"target must be one of {list(brightdata.TARGET_URLS)}")
    configured = brightdata.is_configured()
    with SessionLocal() as session:
        job = ScrapeJobRow(
            target=request.target,
            query=request.query,
            status="queued" if configured else "pending_no_key",
            detail="" if configured else "BRIGHT_DATA env var not set",
        )
        session.add(job)
        session.commit()
        job_id = job.id
    if configured:
        try:
            result = await brightdata.fetch(request.target, request.query)
            with SessionLocal() as session:
                row = session.get(ScrapeJobRow, job_id)
                row.status = "fetched"
                row.detail = f"unlocker returned {len(str(result))} bytes"
                session.commit()
        except Exception as exc:
            with SessionLocal() as session:
                row = session.get(ScrapeJobRow, job_id)
                row.status = "error"
                row.detail = str(exc)[:500]
                session.commit()
    with SessionLocal() as session:
        job = session.get(ScrapeJobRow, job_id)
        return {"job_id": job.id, "status": job.status, "detail": job.detail}


@router.get("/api/scrape/jobs")
def jobs():
    with SessionLocal() as session:
        rows = (
            session.execute(select(ScrapeJobRow).order_by(ScrapeJobRow.id.desc()).limit(50))
            .scalars()
            .all()
        )
    return [
        {
            "id": r.id,
            "target": r.target,
            "query": r.query,
            "status": r.status,
            "detail": r.detail,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]


@router.post("/api/public/brightdata/webhook")
async def brightdata_webhook(request: Request):
    secret = os.getenv("SIGNING_SECRET")
    if not secret:
        raise HTTPException(503, "SIGNING_SECRET not configured")
    body = await request.body()
    signature = request.headers.get("X-Signature", "")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "invalid signature")

    payload = await request.json()
    ingested = 0
    moss_docs = []
    with SessionLocal() as session:
        for item in payload.get("videos", []):
            if not item.get("id") or not item.get("url"):
                continue
            existing = session.get(VideoRow, item["id"])
            if existing is None:
                session.add(
                    VideoRow(
                        id=item["id"],
                        title=item.get("title", ""),
                        channel=item.get("channel", ""),
                        thumbnail=item.get("thumbnail", ""),
                        duration=item.get("duration", 0),
                        url=item["url"],
                        published_at=item.get("published_at", ""),
                        tags=item.get("tags", []),
                        transcript_excerpt=item.get("transcript_excerpt", ""),
                        master_slug=item.get("master_slug", ""),
                        rank=item.get("rank", 50),
                        data={k: item[k] for k in ("transcript", "chapters") if k in item},
                    )
                )
            ingested += 1
            moss_docs.append(
                {
                    "id": f"video-{item['id']}",
                    "text": f"{item.get('title', '')}. {item.get('transcript_excerpt', '')}",
                    "metadata": {
                        "title": item.get("title", ""),
                        "url": item["url"],
                        "video_id": item["id"],
                        "master_slug": item.get("master_slug", ""),
                    },
                }
            )
        session.commit()
    if moss_docs:
        try:
            await vector_store.add("lessons", moss_docs)
        except Exception:
            logger.exception("Moss ingestion failed for webhook payload")
    return {"ingested": ingested}
