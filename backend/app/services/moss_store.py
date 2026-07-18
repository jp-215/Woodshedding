"""Moss vector store — semantic search over masters / lessons / transcripts.

Two drivers behind one interface:

  MossDriver   — the real Moss cloud (docs.moss.dev): sub-10ms in-memory
                 retrieval, Moss-side embeddings (moss-minilm). Selected when
                 MOSS_PROJECT_ID + MOSS_PROJECT_KEY are set AND the `moss`
                 SDK is importable (it ships no macOS x86_64 wheels, so
                 Intel-Mac dev boxes fall back automatically; Docker/Railway
                 use the real thing).
  LocalDriver  — in-process hashed-ngram cosine search. Deterministic, no
                 network, keeps tests and keyless dev fully functional.

Collections (per the frontend contract): masters, lessons, transcripts.
Documents are {id, text, metadata}; search hits are
{collection, id, title, snippet, score, payload}.
"""

import hashlib
import logging
import os
import re
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

COLLECTIONS = ("masters", "lessons", "transcripts")
SNIPPET_LEN = 220


def _hit(collection: str, doc_id: str, text: str, metadata: dict, score: float) -> dict:
    metadata = metadata or {}
    return {
        "collection": collection,
        "id": doc_id,
        "title": metadata.get("title", doc_id),
        "snippet": text[:SNIPPET_LEN],
        "score": round(float(score), 4),
        "payload": metadata,
    }


class LocalDriver:
    """Deterministic in-process fallback: hashed word/char-ngram embeddings."""

    name = "local"
    DIM = 512

    def __init__(self):
        self._docs: Dict[str, List[dict]] = {c: [] for c in COLLECTIONS}
        self._matrix: Dict[str, Optional[np.ndarray]] = {c: None for c in COLLECTIONS}

    @classmethod
    def _embed(cls, text: str) -> np.ndarray:
        v = np.zeros(cls.DIM, dtype=np.float64)
        tokens = re.findall(r"[a-z0-9']+", text.lower())
        for tok in tokens:
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % cls.DIM] += 2.0
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                v[int(hashlib.md5(tri.encode()).hexdigest(), 16) % cls.DIM] += 1.0
        norm = np.linalg.norm(v)
        return v / norm if norm > 0 else v

    async def ensure_ready(self, seed_docs: Dict[str, List[dict]]) -> None:
        for collection, docs in seed_docs.items():
            if docs:
                await self.add(collection, docs)

    async def add(self, collection: str, docs: List[dict]) -> None:
        existing = {d["id"] for d in self._docs[collection]}
        for doc in docs:
            if doc["id"] not in existing:
                self._docs[collection].append(doc)
        vectors = [self._embed(d["text"]) for d in self._docs[collection]]
        self._matrix[collection] = np.vstack(vectors) if vectors else None

    async def search(self, collections: List[str], query: str, k: int) -> List[dict]:
        qv = self._embed(query)
        hits = []
        for collection in collections:
            matrix = self._matrix.get(collection)
            if matrix is None:
                continue
            scores = matrix @ qv
            order = np.argsort(scores)[::-1][:k]
            for idx in order:
                doc = self._docs[collection][int(idx)]
                if scores[idx] <= 0:
                    continue
                hits.append(
                    _hit(collection, doc["id"], doc["text"], doc.get("metadata"), scores[idx])
                )
        hits.sort(key=lambda h: h["score"], reverse=True)
        return hits[:k]


class MossDriver:
    """Real Moss cloud driver (async MossClient)."""

    name = "cloud"
    MODEL_ID = "moss-minilm"

    def __init__(self, project_id: str, project_key: str):
        from moss import MossClient  # imported lazily; not installable everywhere

        self._client = MossClient(project_id, project_key)
        self._loaded: set = set()

    @staticmethod
    def _to_docs(docs: List[dict]):
        from moss import DocumentInfo

        return [
            DocumentInfo(id=d["id"], text=d["text"], metadata=d.get("metadata") or {})
            for d in docs
        ]

    async def ensure_ready(self, seed_docs: Dict[str, List[dict]]) -> None:
        existing = {i.name for i in await self._client.list_indexes()}
        for collection, docs in seed_docs.items():
            if collection not in existing:
                if not docs:
                    continue  # empty index (transcripts) is created on first add
                logger.info("Moss: creating index '%s' (%d docs)", collection, len(docs))
                await self._client.create_index(
                    collection, self._to_docs(docs), self.MODEL_ID
                )
            await self._client.load_index(collection)
            self._loaded.add(collection)
        logger.info("Moss: loaded indexes %s", sorted(self._loaded))

    async def add(self, collection: str, docs: List[dict]) -> None:
        if not docs:
            return
        if collection not in self._loaded:
            existing = {i.name for i in await self._client.list_indexes()}
            if collection not in existing:
                await self._client.create_index(
                    collection, self._to_docs(docs), self.MODEL_ID
                )
            else:
                await self._client.add_docs(collection, self._to_docs(docs))
            await self._client.load_index(collection)
            self._loaded.add(collection)
            return
        await self._client.add_docs(collection, self._to_docs(docs))

    async def search(self, collections: List[str], query: str, k: int) -> List[dict]:
        from moss import QueryOptions

        ready = [c for c in collections if c in self._loaded]
        if not ready:
            return []
        if len(ready) == 1:
            result = await self._client.query(
                ready[0], query, QueryOptions(top_k=k, alpha=0.6)
            )
            return [
                _hit(ready[0], d.id, d.text or "", d.metadata, d.score)
                for d in result.docs
            ]
        # Multi-index search is embedding-only (alpha ignored by Moss)
        result = await self._client.query_multi_index(
            ready, query, QueryOptions(top_k=k)
        )
        return [
            _hit(getattr(d, "index_name", None) or result.index_name or "unknown",
                 d.id, d.text or "", d.metadata, d.score)
            for d in result.docs
        ]


class VectorStore:
    """Facade that picks a driver at startup and degrades gracefully."""

    def __init__(self):
        self.driver = LocalDriver()

    @property
    def name(self) -> str:
        return self.driver.name

    async def startup(self, seed_docs: Dict[str, List[dict]]) -> None:
        project_id = os.getenv("MOSS_PROJECT_ID")
        project_key = os.getenv("MOSS_PROJECT_KEY")
        if project_id and project_key:
            try:
                driver = MossDriver(project_id, project_key)
                await driver.ensure_ready(seed_docs)
                self.driver = driver
                return
            except ImportError:
                logger.warning(
                    "Moss creds set but the 'moss' SDK is not installed on this "
                    "platform (no macOS x86_64 wheels) — using local vector search"
                )
            except Exception:
                logger.exception("Moss cloud unavailable — using local vector search")
        await self.driver.ensure_ready(seed_docs)

    async def add(self, collection: str, docs: List[dict]) -> None:
        await self.driver.add(collection, docs)

    async def search(self, collections: List[str], query: str, k: int = 8) -> List[dict]:
        collections = [c for c in collections if c in COLLECTIONS]
        if not collections:
            collections = list(COLLECTIONS)
        return await self.driver.search(collections, query, k)


vector_store = VectorStore()


def build_seed_docs(masters: List[dict], lessons: List[dict]) -> Dict[str, List[dict]]:
    """Convert seed JSON into Moss documents (id, text, metadata)."""
    master_docs = []
    for m in masters:
        techniques = " ".join(f"{t['title']}: {t['body']}" for t in m.get("techniques", []))
        quotes = " ".join(q["text"] for q in m.get("quotes", []))
        text = f"{m['name']} — {m['instrument']}, {m['era']}. {m['tagline']} {m['bio']} {techniques} {quotes}"
        master_docs.append(
            {
                "id": m["slug"],
                "text": text,
                "metadata": {
                    "title": m["name"],
                    "url": m.get("wiki_url", ""),
                    "slug": m["slug"],
                    "instrument": m["instrument"],
                    "era": m["era"],
                    "tagline": m["tagline"],
                },
            }
        )
    lesson_docs = [
        {
            "id": lesson["id"],
            "text": f"{lesson['title']}. {lesson['body']}",
            "metadata": {
                "title": lesson["title"],
                "url": "",
                "topic": lesson.get("topic", ""),
            },
        }
        for lesson in lessons
    ]
    return {"masters": master_docs, "lessons": lesson_docs, "transcripts": []}
