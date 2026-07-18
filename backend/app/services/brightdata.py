"""Bright Data client — Web Unlocker request API.

Wire shape (provided by the team):

    curl https://api.brightdata.com/request \
      -H "Content-Type: application/json" \
      -H "Authorization: Bearer $BRIGHT_DATA" \
      -d '{"zone": "music", "url": "...", "format": "json", "data_format": "parsed"}'

The API key lives in the BRIGHT_DATA env var on Railway (BRIGHTDATA_API_KEY
also accepted). Zone defaults to "music" (override with BRIGHTDATA_ZONE).
Without a key, scrape jobs are recorded as pending_no_key so the pipeline
is inspectable before credentials arrive.
"""

import logging
import os
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

BRIGHTDATA_ENDPOINT = "https://api.brightdata.com/request"

# What each scrape target maps to. Query is interpolated into the URL.
TARGET_URLS = {
    "wikipedia": "https://en.wikipedia.org/wiki/{query}",
    "youtube": "https://www.youtube.com/results?search_query={query}",
    "allaboutjazz": "https://www.allaboutjazz.com/search?q={query}",
    "google": "https://www.google.com/search?q={query}",
}


def api_key() -> Optional[str]:
    return os.getenv("BRIGHT_DATA") or os.getenv("BRIGHTDATA_API_KEY")


def zone() -> str:
    return os.getenv("BRIGHTDATA_ZONE", "music")


def is_configured() -> bool:
    return api_key() is not None


async def fetch(target: str, query: str) -> dict:
    """Run one unlocker request. Raises on HTTP errors; caller records status."""
    if target not in TARGET_URLS:
        raise ValueError(f"unknown scrape target: {target}")
    url = TARGET_URLS[target].format(query=query.replace(" ", "+"))
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            BRIGHTDATA_ENDPOINT,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key()}",
            },
            json={
                "zone": zone(),
                "url": url,
                "format": "json",
                "data_format": "parsed",
            },
        )
        response.raise_for_status()
        return response.json()
