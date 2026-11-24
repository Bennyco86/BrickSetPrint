"""Most popular: LEGO bestsellers for 30 days, Brickset owner counts for 1 year and all time."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from backend.api.integrations import bestsellers, brickset
from backend.api.routes import browse
from backend.tests.test_browse import FakeCache


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    FakeCache.store = {}
    monkeypatch.setattr(browse, "DbApiCache", FakeCache)


def run(period):
    return asyncio.run(browse.popular_sets(period=period, db=None))


def test_30_days_uses_lego_bestsellers(monkeypatch):
    async def fake(cache, refresh=False):
        return {"results": [{"set_num": "43015-1", "name": "Lionel Messi", "pieces": 958, "image_url": None}], "stale": False}
    monkeypatch.setattr(bestsellers, "load_bestsellers", fake)
    result = run("30d")
    assert [r.set_num for r in result.results] == ["43015-1"] and "bestsellers" in result.source


def test_brickset_periods_need_a_key(monkeypatch):
    monkeypatch.setattr(brickset.settings, "brickset_api_key", "")
    result = run("all")
    assert result.needs_key and result.key_page.startswith("https://brickset.com") and not result.results


def test_one_year_keeps_recent_sets_most_owned_first(monkeypatch):
    monkeypatch.setattr(brickset.settings, "brickset_api_key", "test-key")
    now = datetime.now(UTC)
    calls = []

    async def fake_get(params):
        calls.append(params)
        return [
            {"number": "75192", "numberVariant": 1, "name": "Falcon", "year": 2017, "pieces": 7541,
             "launchDate": "2017-10-01T00:00:00Z", "collections": {"ownedBy": 9000}},
            {"number": "10333", "numberVariant": 1, "name": "Barad-dur", "year": now.year, "pieces": 5471,
             "launchDate": (now - timedelta(days=40)).strftime("%Y-%m-%dT00:00:00Z"), "collections": {"ownedBy": 3000},
             "image": {"imageURL": "https://images.brickset.com/sets/images/10333-1.jpg"}},
            {"number": "5008", "numberVariant": 1, "name": "Tote bag", "year": now.year, "pieces": None,
             "launchDate": None, "collections": {"ownedBy": 50}},
        ]
    monkeypatch.setattr(brickset, "_get_sets", fake_get)
    result = run("1y")
    assert [r.set_num for r in result.results] == ["10333-1"]           # old and part-less entries dropped
    assert result.results[0].owned_by == 3000 and calls[0]["orderBy"] == "OwnCountDESC"
    assert str(now.year) in calls[0]["year"]
    run("1y")
    assert len(calls) == 1                                                # cached for a day
    with pytest.raises(HTTPException):
        run("week")
    run("all")
    assert calls[-1]["year"].startswith("1949,") and calls[-1]["year"].endswith(str(now.year))   # never an empty filter


def test_brickset_error_does_not_leak_the_key(monkeypatch):
    monkeypatch.setattr(brickset.settings, "brickset_api_key", "secret-123")

    async def refuse(params):
        raise brickset.BricksetError("Brickset did not accept the API key; check it in Browse > Most popular")
    monkeypatch.setattr(brickset, "_get_sets", refuse)
    with pytest.raises(HTTPException) as error:
        run("all")
    assert "secret-123" not in str(error.value.detail)
