import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import aiohttp
import pytest

from backend.api.integrations import bestsellers


class Cache:
    def __init__(self, data=None):
        self.data = data

    def get(self, key):
        return self.data

    def set(self, key, value):
        self.data = value


def test_parser_uses_only_product_lists_and_deduplicates():
    products = [
        {"item": {"sku": "10281", "name": "Bonsai", "pieceCount": {"value": 878}, "image": ["https://example.com/a.png"]}},
        {"item": {"sku": "10281", "name": "Repeated"}},
        {"item": {"sku": "bad", "name": "Not a set"}},
        {"item": {"sku": "10311", "name": "Orchid", "pieceCount": {"value": "N/A"}}},
    ]
    html = '<a href="/product/unrelated-99999">Navigation</a>'
    html += '<script type="application/ld+json">' + json.dumps({"@type": "ItemList", "itemListElement": products}) + '</script>'
    rows = bestsellers.parse_products(html)
    assert [row["set_num"] for row in rows] == ["10281-1", "10311-1"]
    assert rows[0]["pieces"] == 878 and rows[1]["pieces"] is None


def test_changed_source_does_not_match_unrelated_links():
    assert bestsellers.parse_products('<a href="/product/bonsai-10281">Bonsai</a>') == []
    assert bestsellers.parse_products('<script type="application/ld+json">invalid</script>') == []


@pytest.mark.asyncio
async def test_daily_cache_avoids_repeat_requests(monkeypatch):
    fetch = AsyncMock(return_value=[{"set_num": "10281-1", "name": "Bonsai"}])
    monkeypatch.setattr(bestsellers, "fetch_products", fetch)
    cache = Cache()
    first = await bestsellers.load_bestsellers(cache)
    second = await bestsellers.load_bestsellers(cache)
    assert first["count"] == 1 and first == second
    fetch.assert_awaited_once()
    await bestsellers.load_bestsellers(cache, refresh=True)
    fetch.assert_awaited_once()  # refresh has a one-minute cooldown


@pytest.mark.asyncio
async def test_failed_refresh_keeps_dated_saved_list(monkeypatch):
    monkeypatch.setattr(bestsellers, "fetch_products", AsyncMock(side_effect=aiohttp.ClientError()))
    saved = {"results": [{"set_num": "10281-1"}], "updated_at": (datetime.now(UTC) - timedelta(days=2)).isoformat()}
    cache = Cache(saved)
    result = await bestsellers.load_bestsellers(cache)
    assert result["stale"] and result["updated_at"] == saved["updated_at"]
    assert result["results"] == saved["results"] and cache.data == saved
    with pytest.raises(ValueError, match="normal search still works"):
        await bestsellers.load_bestsellers(Cache())
