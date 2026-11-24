from unittest.mock import AsyncMock, Mock, patch

import pytest

from backend.api.integrations.rebrickable import RebrickableClient
from backend.api.routes import search


@pytest.mark.asyncio
@pytest.mark.parametrize(('typed','expected'), [('starwars','star wars'), ('DARTHVADER','darth vader'), ('  star   wars  ','star wars'), ('43015-1','43015-1')])
async def test_catalogue_search_normalizes_joined_names(typed, expected):
    client = RebrickableClient(api_key='fake-test-key')
    with patch.object(client, '_make_request', AsyncMock(return_value={'results':[], 'count':0})) as request:
        await client.search_sets(typed, page=2, page_size=50)
    assert request.call_args.args[1] == {'search':expected, 'page':2, 'page_size':50}


@pytest.mark.asyncio
async def test_number_search_is_not_limited_to_one_cached_set():
    data = {'results':[
        {'set_num':'43015-1','name':'One','pieces':958},
        {'set_num':'43011-1','name':'Two','pieces':500},
    ], 'count':2, 'page':1, 'page_size':20, 'next':None, 'previous':None}
    client = Mock()
    client.search_sets = AsyncMock(return_value=data)
    cache = Mock()
    cache.get.return_value = []
    with patch.object(search, 'RebrickableClient', return_value=client), patch.object(search, 'DbApiCache', return_value=cache):
        result = await search.search_sets(query='430',page=1,page_size=20,db=Mock(),current_user='test-user')
    client.search_sets.assert_awaited_once_with('430',1,20)
    assert result.count == 2
    assert [r.set_num for r in result.results] == ['43015-1','43011-1']
