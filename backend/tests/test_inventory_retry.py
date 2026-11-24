from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest

from backend.api.integrations import rebrickable


class Response:
    def __init__(self, status):
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        if self.status != 200:
            raise aiohttp.ClientResponseError(Mock(), (), status=self.status)

    async def json(self):
        return {"results": []}


@pytest.mark.asyncio
@pytest.mark.parametrize('statuses,calls,succeeds', [([502, 200], 2, True), ([401], 1, False), ([503,503,503], 3, False)])
async def test_transient_errors_retry_but_auth_errors_do_not(statuses, calls, succeeds):
    session = Mock(get=Mock(side_effect=[Response(status) for status in statuses]))
    manager = Mock(__aenter__=AsyncMock(return_value=session), __aexit__=AsyncMock(return_value=False))
    with patch.object(rebrickable.aiohttp, 'ClientSession', return_value=manager) as factory, patch.object(rebrickable.asyncio, 'sleep', new_callable=AsyncMock):
        client = rebrickable.RebrickableClient(api_key='test-only')
        if succeeds:
            assert await client._make_request('sets/') == {'results': []}
        else:
            with pytest.raises(aiohttp.ClientResponseError):
                await client._make_request('sets/')
    assert session.get.call_count == calls
    assert factory.call_args.kwargs['timeout'].total == 15


@pytest.mark.asyncio
async def test_small_pages_keep_all_rows_and_cache_only_complete_inventory():
    def row(part, quantity):
        return {'part': {'part_num': part}, 'quantity': quantity, 'color': {}}
    request = AsyncMock(side_effect=[{'results':[row('3001',2)], 'next':'page2'}, {'results':[row('3002',3)], 'next':None}])
    cache = Mock(get=Mock(return_value=None))
    with patch.object(rebrickable.RebrickableClient, '_make_request', request):
        result = await rebrickable.RebrickableClient(api_key='test-only',cache=cache).get_set_parts('10333-1')
    assert [(p['part_num'],p['quantity']) for p in result] == [('3001',2),('3002',3)]
    assert [call.args[1]['page'] for call in request.await_args_list] == [1,2]
    assert all(call.args[1]['page_size'] == 200 for call in request.await_args_list)
    cache.set.assert_called_once()
    cache.reset_mock()
    with patch.object(rebrickable.RebrickableClient,'_make_request', AsyncMock(side_effect=[{'results':[row('3001',2)],'next':'page2'}, TimeoutError()])):
        with pytest.raises(TimeoutError):
            await rebrickable.RebrickableClient(api_key='test-only',cache=cache).get_set_parts('10333-1')
    cache.set.assert_not_called()
