"""Brickset API v3: how many Brickset members own or want each set.

Used for "most popular": owners are the closest free measure of how popular a set is.
A personal API key is needed (free, from https://brickset.com/tools/webservices/requestkey).
The key is only sent to brickset.com and never logged.
"""
import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import aiohttp

from backend.config import settings

logger = logging.getLogger(__name__)
URL = "https://brickset.com/api/v3.asmx/getSets"
KEY_PAGE = "https://brickset.com/tools/webservices/requestkey"


class BricksetError(Exception):
    pass


async def _get_sets(params: dict) -> list:
    key = (settings.brickset_api_key or "").strip()
    if not key:
        raise BricksetError("no key")
    query = {"apiKey": key, "userHash": "", "params": json.dumps(params)}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        for attempt in range(3):
            try:
                async with session.get(URL, params=query, headers={"User-Agent": "BrickGen/1.0"}) as response:
                    if response.status in (429, 500, 502, 503, 504) and attempt < 2:
                        await asyncio.sleep(1.5 * 2 ** attempt)
                        continue
                    response.raise_for_status()
                    data = await response.json(content_type=None)
                break
            except (aiohttp.ClientConnectionError, asyncio.TimeoutError):
                if attempt == 2:
                    raise BricksetError("Brickset did not answer; try again later") from None
                await asyncio.sleep(1.5 * 2 ** attempt)
    if data.get("status") != "success":
        message = str(data.get("message") or "Brickset refused the request")
        if "key" in message.lower():
            message = "Brickset did not accept the API key; check it in Browse > Most popular"
        raise BricksetError(message[:200])
    return data.get("sets", [])


def _row(s: dict) -> dict:
    image = s.get("image") or {}
    collections = s.get("collections") or {}
    variant = s.get("numberVariant") or 1
    return {"set_num": f"{s.get('number')}-{variant}", "name": s.get("name", ""), "year": s.get("year"),
            "theme": s.get("theme"), "subtheme": s.get("subtheme"), "pieces": s.get("pieces"),
            "image_url": image.get("imageURL") or image.get("thumbnailURL"),
            "owned_by": collections.get("ownedBy"), "wanted_by": collections.get("wantedBy"),
            "launch_date": s.get("launchDate")}


async def most_owned(period: str, limit: int = 48) -> list:
    """period 'year': sets released in the last 12 months; 'all': every set. Most owned first."""
    params = {"orderBy": "OwnCountDESC", "pageSize": 200 if period == "year" else limit}
    now = datetime.now(UTC)
    # Brickset refuses a search with no filter ("No valid parameters"), so all time = every year.
    first = now.year - 1 if period == "year" else 1949
    params["year"] = ",".join(str(year) for year in range(first, now.year + 1))
    rows = [_row(s) for s in await _get_sets(params)]
    rows = [r for r in rows if r["pieces"]]                      # skip gear and books
    if period == "year":
        cutoff = now - timedelta(days=365)

        def recent(row):
            try:
                return datetime.fromisoformat(str(row["launch_date"]).replace("Z", "+00:00")).replace(tzinfo=UTC) >= cutoff
            except (TypeError, ValueError):
                return row["year"] == now.year                    # no launch date: this year only
        rows = [r for r in rows if recent(r)]
    return rows[:limit]
