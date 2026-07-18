"""C. Semantic search — POST /api/search (Moss-powered).

Powers the frontend's command-K palette and the coach's RAG retrieval.
"""

from typing import List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.moss_store import COLLECTIONS, vector_store

router = APIRouter()


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    collections: Optional[List[str]] = None
    k: int = Field(default=8, ge=1, le=50)


@router.post("/api/search")
async def search(request: SearchRequest):
    collections = request.collections or list(COLLECTIONS)
    results = await vector_store.search(collections, request.query, request.k)
    return {"results": results}
