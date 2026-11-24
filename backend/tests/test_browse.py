"""Browse by category: merging sub-categories, sorting, paging and caching."""
import asyncio

import pytest
from fastapi import HTTPException

from backend.api.routes import browse

THEMES = [{"id": 158, "name": "Star Wars", "parent_id": None},
          {"id": 171, "name": "Ultimate Collector Series", "parent_id": 158},
          {"id": 1, "name": "Technic", "parent_id": None}]
SETS = {158: [{"set_num": "75440-1", "name": "AT-AT", "year": 2026, "theme_id": 158, "num_parts": 525, "set_img_url": None},
              {"set_num": "7140-1", "name": "X-wing Fighter", "year": 1999, "theme_id": 158, "num_parts": 263, "set_img_url": None}],
        171: [{"set_num": "75192-1", "name": "Millennium Falcon", "year": 2017, "theme_id": 171, "num_parts": 7541, "set_img_url": None}]}


class FakeCache:
    store = {}

    def __init__(self, _db=None):
        pass

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ttl_seconds=None):
        self.store[key] = value


class FakeClient:
    calls = []

    async def _make_request(self, endpoint, params=None):
        self.calls.append((endpoint, dict(params or {})))
        if endpoint == "themes/":
            return {"results": THEMES}
        rows = SETS.get(params.get("theme_id"), [])
        return {"count": len(rows), "results": rows, "next": None}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeCache.store, FakeClient.calls = {}, []
    monkeypatch.setattr(browse, "DbApiCache", FakeCache)
    monkeypatch.setattr(browse, "RebrickableClient", FakeClient)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(browse.asyncio, "sleep", lambda *_: real_sleep(0))


def run(**kwargs):
    args = dict(theme_id=None, include_subthemes=True, min_year=None, max_year=None, min_parts=None, max_parts=None,
                search=None, buildable_only=True, sort="newest", page=1, page_size=24, db=None)
    args.update(kwargs)
    return asyncio.run(browse.browse_sets(**args))


def test_category_includes_its_sub_categories_sorted_and_named():
    result = run(theme_id=158, sort="most_pieces")
    assert [r.set_num for r in result.results] == ["75192-1", "75440-1", "7140-1"]
    assert result.count == 3 and result.themes_included == 2
    falcon = result.results[0]
    assert (falcon.theme, falcon.subtheme) == ("Star Wars", "Ultimate Collector Series")
    assert [r.set_num for r in run(theme_id=158, include_subthemes=False).results] == ["75440-1", "7140-1"]


def test_paging_and_caching():
    first = run(theme_id=158, page=1, page_size=2)
    second = run(theme_id=158, page=2, page_size=2)
    assert [r.set_num for r in first.results + second.results] == ["75440-1", "75192-1", "7140-1"]
    set_calls = [c for c in FakeClient.calls if c[0] == "sets/"]
    assert len(set_calls) == 2                       # one per category; the second page came from the cache
    assert FakeCache.store["rebrickable:set:75192-1"]["name"] == "Millennium Falcon"


def test_filters_reach_rebrickable_and_bad_input_is_refused():
    run(theme_id=1, min_year=2020, max_year=2010, search="  crane  ")
    params = [c[1] for c in FakeClient.calls if c[0] == "sets/"][-1]
    assert params["min_year"] == 2010 and params["max_year"] == 2020 and params["search"] == "crane"
    assert params["min_parts"] == 1                  # entries with no parts list are hidden by default
    run(theme_id=1, buildable_only=False)
    assert "min_parts" not in [c[1] for c in FakeClient.calls if c[0] == "sets/"][-1]
    with pytest.raises(HTTPException):
        run(sort="price")
    with pytest.raises(HTTPException):
        run(theme_id=99999)


def test_theme_paths():
    themes = asyncio.run(browse.load_themes(FakeCache(), FakeClient()))
    assert next(t for t in themes if t["id"] == 171)["path"] == "Star Wars › Ultimate Collector Series"
    assert browse.descendants(themes, 158) == [158, 171]
