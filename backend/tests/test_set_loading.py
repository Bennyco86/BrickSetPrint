from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest
from fastapi import HTTPException

from backend.api.routes import search
from backend.api.integrations.rebrickable import CACHE_KEY_SET, CACHE_KEY_SET_PARTS
from backend.api.integrations.bestsellers import CACHE_KEY as BESTSELLERS_KEY


SET = {"set_num": "10333-1", "name": "Barad-dur", "pieces": 5478}


def cache_with(entries):
    cache = Mock()
    cache.get.side_effect = entries.get
    return cache


@pytest.mark.asyncio
async def test_cached_metadata_does_not_wait_for_inventory_or_invent_count():
    cache = cache_with({f"{CACHE_KEY_SET}10333-1": SET})
    with patch.object(search, 'DbApiCache', return_value=cache), patch.object(search, 'RebrickableClient') as client:
        detail = await search.get_set_detail('10333-1', db=Mock(), current_user='test')
    client.assert_not_called()
    assert detail.name == SET['name'] and detail.pieces == 5478 and detail.parts_count is None


@pytest.mark.asyncio
async def test_bestseller_details_open_without_external_request():
    cache = cache_with({BESTSELLERS_KEY: {"results": [SET]}})
    with patch.object(search, 'DbApiCache', return_value=cache), patch.object(search, 'RebrickableClient') as client:
        detail = await search.get_set_detail('10333-1', db=Mock(), current_user='test')
    client.assert_not_called()
    assert detail.set_num == '10333-1'


@pytest.mark.asyncio
async def test_unique_ids_ignore_repeated_colours_quantities_and_spares():
    parts = [{"part_num": "3001", "quantity": 50}, {"part_num": "3001", "color": "Blue"},
             {"part_num": "3002"}, {"part_num": "9999", "is_spare": True}]
    cache = cache_with({f"{CACHE_KEY_SET}10333-1": SET, f"{CACHE_KEY_SET_PARTS}10333-1": parts})
    with patch.object(search, 'DbApiCache', return_value=cache):
        detail = await search.get_set_detail('10333', db=Mock(), current_user='test')
    assert detail.parts_count == 2


@pytest.mark.asyncio
async def test_uncached_details_fetch_metadata_only():
    cache = cache_with({})
    client = Mock(search_sets=AsyncMock(return_value={"results": [dict(SET)]}), get_set_parts=AsyncMock())
    with patch.object(search, 'DbApiCache', return_value=cache), patch.object(search, 'RebrickableClient', return_value=client):
        detail = await search.get_set_detail('10333', db=Mock(), current_user='test')
    client.search_sets.assert_awaited_once_with('10333-1', page=1, page_size=1)
    client.get_set_parts.assert_not_awaited()
    assert detail.parts_count is None


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [TimeoutError(), aiohttp.ClientResponseError(Mock(), (), status=502)])
async def test_inventory_outage_has_actionable_error(failure):
    client = Mock(get_set_parts=AsyncMock(side_effect=failure))
    with patch.object(search, 'DbApiCache', return_value=Mock()), patch.object(search, 'RebrickableClient', return_value=client):
        with pytest.raises(HTTPException) as caught:
            await search.get_set_parts('10333-1', db=Mock(), current_user='test')
    assert caught.value.status_code == 503
    assert 'try loading' in caught.value.detail.lower()
    assert 'http' not in caught.value.detail
