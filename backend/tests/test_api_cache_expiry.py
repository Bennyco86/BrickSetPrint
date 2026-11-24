"""Cache entries with an expiry time can be read back (SQLite drops the time zone)."""
from datetime import UTC, datetime, timedelta

from backend.core.api_cache import DbApiCache


class Row:
    def __init__(self, value, expires_at):
        self.key, self.value, self.expires_at = "k", value, expires_at


class Session:
    def __init__(self, row):
        self.row, self.deleted = row, False

    def query(self, _model):
        return self

    def filter(self, *_):
        return self

    def first(self):
        return self.row

    def delete(self, _row):
        self.deleted = True

    def commit(self):
        pass


def cache_for(row):
    cache = DbApiCache(Session(row))
    cache._model = type("ApiCache", (), {"key": None})
    return cache


def test_naive_expiry_from_sqlite_is_treated_as_utc():
    future = (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None)
    assert cache_for(Row('[1, 2]', future)).get("k") == [1, 2]
    past = (datetime.now(UTC) - timedelta(hours=1)).replace(tzinfo=None)
    cache = cache_for(Row('[1]', past))
    assert cache.get("k") is None and cache._session.deleted
