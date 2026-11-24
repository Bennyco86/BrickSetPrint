"""Browse LEGO sets by category (Rebrickable themes), year and size.

Rebrickable's theme filter only returns sets filed directly under that theme, so a category with
sub-categories is fetched theme by theme and merged here. Every Rebrickable answer is cached
(themes for a week, set lists for an hour) to stay well inside the API allowance.
"""
import asyncio
import json
import logging
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api.integrations.rebrickable import CACHE_KEY_SET, RebrickableClient
from backend.auth import get_current_user
from backend.core.api_cache import DbApiCache
from backend.database import get_db
from backend.models.schemas import SetSearchResult

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/browse", dependencies=[Depends(get_current_user)])

THEMES_KEY = "rebrickable:themes_v1"
SETS_KEY = "rebrickable:browse_v1:"
THEMES_TTL, SETS_TTL = 7 * 24 * 3600, 3600
MAX_THEMES = 25              # sub-categories merged for one category
MAX_PER_THEME = 3000         # sets read from one category (3 pages of 1000)
ORDERING = {"newest": ("-year", lambda s: (-(s.get("year") or 0), s.get("name", ""))),
            "oldest": ("year", lambda s: ((s.get("year") or 9999), s.get("name", ""))),
            "name": ("name", lambda s: s.get("name", "").casefold()),
            "most_pieces": ("-num_parts", lambda s: (-(s.get("num_parts") or 0), s.get("name", ""))),
            "fewest_pieces": ("num_parts", lambda s: ((s.get("num_parts") or 0), s.get("name", "")))}


class Theme(BaseModel):
    id: int
    name: str
    parent_id: Optional[int] = None
    path: str


class BrowseResponse(BaseModel):
    results: List[SetSearchResult]
    count: int
    page: int
    page_size: int
    themes_included: int
    note: Optional[str] = None


async def load_themes(cache: DbApiCache, client: Optional[RebrickableClient] = None) -> List[Dict]:
    themes = cache.get(THEMES_KEY)
    if themes is None:
        client = client or RebrickableClient()
        data = await client._make_request("themes/", {"page_size": 1000})
        themes = [{"id": t["id"], "name": t["name"], "parent_id": t.get("parent_id")} for t in data.get("results", [])]
        cache.set(THEMES_KEY, themes, ttl_seconds=THEMES_TTL)
    by_id = {t["id"]: t for t in themes}
    for theme in themes:                      # "Star Wars › Ultimate Collector Series"
        names, current, seen = [], theme, set()
        while current and current["id"] not in seen:
            seen.add(current["id"])
            names.append(current["name"])
            current = by_id.get(current.get("parent_id"))
        theme["path"] = " › ".join(reversed(names))
    return themes


def descendants(themes: List[Dict], theme_id: int) -> List[int]:
    children: Dict[int, List[int]] = {}
    for theme in themes:
        if theme.get("parent_id"):
            children.setdefault(theme["parent_id"], []).append(theme["id"])
    found, queue = [], [theme_id]
    while queue:
        current = queue.pop(0)
        if current not in found:
            found.append(current)
            queue.extend(sorted(children.get(current, [])))
    return found


def _filters(min_year, max_year, min_parts, max_parts, search) -> Dict:
    params = {"min_year": min_year, "max_year": max_year, "min_parts": min_parts, "max_parts": max_parts,
              "search": " ".join(search.split()) if search else None}
    return {k: v for k, v in params.items() if v not in (None, "")}


async def _theme_sets(cache: DbApiCache, client: RebrickableClient, theme_id: int, filters: Dict) -> List[Dict]:
    """Every set filed directly under one theme that matches the filters (cached)."""
    key = f"{SETS_KEY}{theme_id}:{json.dumps(filters, sort_keys=True)}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    sets, page = [], 1
    while len(sets) < MAX_PER_THEME:
        data = await client._make_request("sets/", {**filters, "theme_id": theme_id, "page": page, "page_size": 1000})
        sets += [{k: s.get(k) for k in ("set_num", "name", "year", "theme_id", "num_parts", "set_img_url")}
                 for s in data.get("results", [])]
        if not data.get("next"):
            break
        page += 1
        await asyncio.sleep(1.0)              # Rebrickable asks for about one request a second
    cache.set(key, sets, ttl_seconds=SETS_TTL)
    return sets


def _result(s: Dict, themes_by_id: Dict) -> Dict:
    theme = themes_by_id.get(s.get("theme_id"))
    parent = themes_by_id.get(theme.get("parent_id")) if theme else None
    return {"set_num": s.get("set_num", ""), "name": s.get("name", ""), "year": s.get("year"),
            "theme": (parent or theme or {}).get("name"), "subtheme": theme.get("name") if parent else None,
            "pieces": s.get("num_parts"), "image_url": s.get("set_img_url")}


POPULAR_KEY = "browse:popular_v1:"
PERIODS = {"30d": "LEGO's current bestsellers (New Zealand store)",
           "1y": "Most owned by Brickset members, sets released in the last 12 months",
           "all": "Most owned by Brickset members, all time"}


class PopularSet(SetSearchResult):
    owned_by: Optional[int] = None
    wanted_by: Optional[int] = None


class PopularResponse(BaseModel):
    period: str
    source: str
    results: List[PopularSet]
    needs_key: bool = False
    key_page: Optional[str] = None
    note: Optional[str] = None


@router.get("/popular", response_model=PopularResponse)
async def popular_sets(period: str = Query("30d"), db: Session = Depends(get_db)):
    """Most popular sets: 30 days = LEGO's bestseller list; 1 year and all time = Brickset owner counts."""
    from backend.api.integrations import brickset
    from backend.api.integrations.bestsellers import load_bestsellers
    if period not in PERIODS:
        raise HTTPException(400, f"period must be one of: {', '.join(PERIODS)}")
    cache = DbApiCache(db)
    if period == "30d":
        try:
            data = await load_bestsellers(cache)
        except ValueError as error:
            raise HTTPException(502, str(error)) from None
        rows = [{**r, "year": r.get("year"), "theme": r.get("theme")} for r in data.get("results", [])]
        return PopularResponse(period=period, source=PERIODS[period], results=rows,
                               note=data.get("warning") if data.get("stale") else None)
    if not (brickset.settings.brickset_api_key or "").strip():
        return PopularResponse(period=period, source=PERIODS[period], results=[], needs_key=True, key_page=brickset.KEY_PAGE)
    key = f"{POPULAR_KEY}{period}"
    rows = cache.get(key)
    if rows is None:
        try:
            rows = await brickset.most_owned("year" if period == "1y" else "all")
        except brickset.BricksetError as error:
            raise HTTPException(502, str(error)) from None
        cache.set(key, rows, ttl_seconds=24 * 3600)    # Brickset limits daily calls; owner counts change slowly
    for row in rows:                                  # lets the set page open without another lookup
        cache.set(f"{CACHE_KEY_SET}{row['set_num']}", {k: row.get(k) for k in
                  ("set_num", "name", "year", "theme", "subtheme", "pieces", "image_url")})
    return PopularResponse(period=period, source=PERIODS[period], results=rows)


@router.get("/themes", response_model=List[Theme])
async def list_themes(db: Session = Depends(get_db)):
    try:
        return await load_themes(DbApiCache(db))
    except Exception as error:
        logger.error("Could not load themes: %s", type(error).__name__)
        raise HTTPException(502, "Rebrickable did not return the category list; check the API key and connection") from None


@router.get("/sets", response_model=BrowseResponse)
async def browse_sets(
    theme_id: Optional[int] = Query(None, ge=1),
    include_subthemes: bool = Query(True),
    min_year: Optional[int] = Query(None, ge=1949, le=2100),
    max_year: Optional[int] = Query(None, ge=1949, le=2100),
    min_parts: Optional[int] = Query(None, ge=0, le=20000),
    max_parts: Optional[int] = Query(None, ge=0, le=20000),
    search: Optional[str] = Query(None, max_length=80),
    buildable_only: bool = Query(True),
    sort: str = Query("newest"),
    page: int = Query(1, ge=1, le=500),
    page_size: int = Query(24, ge=1, le=100),
    db: Session = Depends(get_db),
):
    if sort not in ORDERING:
        raise HTTPException(400, f"sort must be one of: {', '.join(ORDERING)}")
    if min_year and max_year and min_year > max_year:
        min_year, max_year = max_year, min_year
    cache, client = DbApiCache(db), RebrickableClient()
    if buildable_only and not min_parts:
        # About 8,400 catalogue entries have no parts list: bags, clothing, books, and sets
        # announced but not yet inventoried. Nothing in them can be printed.
        min_parts = 1
    filters = _filters(min_year, max_year, min_parts, max_parts, search)
    try:
        themes = await load_themes(cache, client)
        themes_by_id = {t["id"]: t for t in themes}
        note = None
        if theme_id is None:
            # No category: Rebrickable pages and sorts the whole catalogue itself.
            key = f"{SETS_KEY}all:{json.dumps({**filters, 'sort': sort, 'page': page, 'size': page_size}, sort_keys=True)}"
            data = cache.get(key)
            if data is None:
                data = await client._make_request("sets/", {**filters, "ordering": ORDERING[sort][0],
                                                             "page": page, "page_size": page_size})
                data = {"count": data.get("count", 0), "results": data.get("results", [])}
                cache.set(key, data, ttl_seconds=SETS_TTL)
            rows, count, included = data["results"], data["count"], 0
        else:
            if theme_id not in themes_by_id:
                raise HTTPException(404, "Unknown category")
            ids = descendants(themes, theme_id) if include_subthemes else [theme_id]
            if len(ids) > MAX_THEMES:
                note = f"This category has {len(ids) - 1} sub-categories; showing the first {MAX_THEMES - 1}. Pick a sub-category to see the rest."
                ids = ids[:MAX_THEMES]
            merged = []
            for number, current in enumerate(ids):
                if number and cache.get(f"{SETS_KEY}{current}:{json.dumps(filters, sort_keys=True)}") is None:
                    await asyncio.sleep(1.0)
                merged += await _theme_sets(cache, client, current, filters)
            merged.sort(key=ORDERING[sort][1])
            count, included = len(merged), len(ids)
            rows = merged[(page - 1) * page_size: page * page_size]
    except HTTPException:
        raise
    except Exception as error:
        logger.error("Browse failed: %s", type(error).__name__)
        raise HTTPException(502, "Rebrickable did not answer; try again in a moment") from None
    results = [_result(s, themes_by_id) for s in rows]
    for result in results:                    # lets the set page open without another lookup
        cache.set(f"{CACHE_KEY_SET}{result['set_num']}", result)
    return BrowseResponse(results=[SetSearchResult(**r) for r in results], count=count, page=page,
                          page_size=page_size, themes_included=included, note=note)
