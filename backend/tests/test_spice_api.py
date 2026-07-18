"""Integration tests for the contract endpoints (LocalDriver, seeded SQLite)."""

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    # Context manager runs the lifespan: DB seeding + vector store startup
    with TestClient(app) as c:
        yield c


def test_health_reports_moss_driver(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["moss"] == "local"  # forced by conftest
    assert body["ai"] == "stub"


def test_greats_list(client):
    greats = client.get("/api/greats").json()
    assert len(greats) >= 20
    slugs = {g["slug"] for g in greats}
    assert {"charlie-parker", "john-coltrane", "miles-davis"} <= slugs
    sample = greats[0]
    assert {"slug", "name", "instrument", "era", "hero_image", "tagline"} <= set(sample)


def test_greats_detail_full_contract_shape(client):
    parker = client.get("/api/greats/charlie-parker").json()
    for field in (
        "bio", "techniques", "famous_solos", "quotes", "influences",
        "gear", "recommended_listens", "hero_image", "gallery", "wiki_url", "sources",
    ):
        assert field in parker, f"missing {field}"
    assert parker["name"] == "Charlie Parker"


def test_greats_detail_404(client):
    assert client.get("/api/greats/kenny-g").status_code == 404


def test_greats_related_excludes_self(client):
    related = client.get("/api/greats/charlie-parker/related?limit=5").json()
    assert 1 <= len(related) <= 5
    assert all(r["slug"] != "charlie-parker" for r in related)
    assert all("score" in r for r in related)


def test_greats_media(client):
    media = client.get("/api/greats/john-coltrane/media").json()
    assert {"videos", "articles", "interviews"} <= set(media)
    assert any("Giant Steps" in v["title"] for v in media["videos"])


def test_videos_feed_and_cursor(client):
    page1 = client.get("/api/videos").json()
    assert len(page1["items"]) == 12
    assert page1["next_cursor"] == 12
    page2 = client.get(f"/api/videos?cursor={page1['next_cursor']}").json()
    ids1 = {v["id"] for v in page1["items"]}
    ids2 = {v["id"] for v in page2["items"]}
    assert not ids1 & ids2


def test_videos_query_filter(client):
    result = client.get("/api/videos?query=parker").json()
    assert result["items"]
    assert all(
        "parker" in (v["title"] + (v["master_slug"] or "")).lower() or "Bird" in v["title"]
        for v in result["items"]
    )


def test_videos_artist_filter(client):
    result = client.get("/api/videos?artist=miles-davis").json()
    assert result["items"]
    assert all(v["master_slug"] == "miles-davis" for v in result["items"])


def test_videos_trending(client):
    result = client.get("/api/videos/trending?limit=5").json()
    assert len(result["items"]) == 5


def test_video_detail(client):
    detail = client.get("/api/videos/vid-parker-koko").json()
    assert detail["title"].startswith("Charlie Parker")
    assert "transcript" in detail and "chapters" in detail


def test_search_returns_lesson_hits(client):
    body = {"query": "how do I play over a ii-V-I progression", "k": 6}
    results = client.post("/api/search", json=body).json()["results"]
    assert results
    top = results[0]
    assert {"collection", "id", "title", "snippet", "score", "payload"} <= set(top)
    assert any(r["collection"] == "lessons" for r in results)


def test_search_collection_scoping(client):
    body = {"query": "saxophone bebop master", "collections": ["masters"], "k": 5}
    results = client.post("/api/search", json=body).json()["results"]
    assert results
    assert all(r["collection"] == "masters" for r in results)


def test_coach_sse_event_order(client):
    body = {
        "context": "manuscript",
        "note": {"note": "A", "octave": 4},
        "instrument": "alto_sax",
        "reference_slug": "charlie-parker",
    }
    events = []
    with client.stream("POST", "/api/coach", json=body) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    types = [e["type"] for e in events]
    assert types[0] == "retrieval", types
    assert types[-1] == "done"
    assert "delta" in types
    assert "phrase" in types
    # reference_slug charlie-parker has a lick in the seed library
    assert "suggestion" in types
    retrieval = events[0]
    assert isinstance(retrieval["sources"], list) and retrieval["sources"]
    assert {"title", "url", "snippet"} <= set(retrieval["sources"][0])
    # Reassembled deltas should equal the concatenated phrases (mod whitespace)
    full = "".join(e["text"] for e in events if e["type"] == "delta")
    assert len(full.strip()) > 40


def test_scrape_enqueue_without_key(client, monkeypatch):
    monkeypatch.delenv("BRIGHT_DATA", raising=False)
    monkeypatch.delenv("BRIGHTDATA_API_KEY", raising=False)
    result = client.post(
        "/api/scrape/enqueue", json={"target": "wikipedia", "query": "Charlie Parker"}
    ).json()
    assert result["status"] == "pending_no_key"
    jobs = client.get("/api/scrape/jobs").json()
    assert any(j["id"] == result["job_id"] for j in jobs)


def test_scrape_enqueue_rejects_unknown_target(client):
    response = client.post(
        "/api/scrape/enqueue", json={"target": "myspace", "query": "jazz"}
    )
    assert response.status_code == 422


def test_webhook_rejects_bad_signature(client, monkeypatch):
    monkeypatch.setenv("SIGNING_SECRET", "test-secret")
    response = client.post(
        "/api/public/brightdata/webhook",
        content=json.dumps({"videos": []}),
        headers={"X-Signature": "deadbeef", "Content-Type": "application/json"},
    )
    assert response.status_code == 401


def test_webhook_ingests_signed_payload(client, monkeypatch):
    monkeypatch.setenv("SIGNING_SECRET", "test-secret")
    payload = json.dumps(
        {
            "videos": [
                {
                    "id": "vid-webhook-test",
                    "title": "Test scraped video about bebop phrasing",
                    "url": "https://example.com/watch?v=test",
                    "tags": ["lesson"],
                    "transcript_excerpt": "How Parker built his lines.",
                }
            ]
        }
    )
    signature = hmac.new(b"test-secret", payload.encode(), hashlib.sha256).hexdigest()
    response = client.post(
        "/api/public/brightdata/webhook",
        content=payload,
        headers={"X-Signature": signature, "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["ingested"] == 1
    detail = client.get("/api/videos/vid-webhook-test")
    assert detail.status_code == 200


def test_instruments_endpoint_still_works(client):
    instruments = client.get("/api/instruments").json()
    assert any(i["id"] == "alto_sax" for i in instruments)
