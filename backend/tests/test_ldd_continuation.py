import struct

import pytest

from backend.core import ldd_source, workflow
from backend.tests.test_workflow import service
from backend.tests.test_geometry_reuse import _write_ldd_box


def test_find_sources_recognises_new_local_ldd_without_remote_success(service, monkeypatch):
    parts = [dict(part_num='117674pr0001',name='Printed face',quantity=1,color='Warm Tan',ldraw_ids=[])]
    service.persist(service.make_inventory('100-1',{'name':'Test','num_parts':1},parts))
    assert service.snapshot('100-1')['metrics']['missing_pieces']==1
    _write_ldd_box(service.ldd_library/'Primitives'/'LOD0','117674')
    def unexpected(*args):
        pytest.fail('Resolved local geometry should not need an online lookup')
    monkeypatch.setattr(workflow,'fetch_unofficial',unexpected)
    result=service.find_sources('100-1')
    assert result['metrics']['local_part_ids']==1
    assert result['source_search']['local_found_ids']==['117674pr0001']
    after=service.snapshot('100-1')
    assert after['metrics']['converted_pieces']==1 and after['metrics']['missing_pieces']==0
    assert after['rows'][0]['plain_shape_substitute']
    assert 'decoration' in after['rows'][0]['reason'].lower()


@pytest.mark.parametrize('data',[b'10GB',b'10GB'+struct.pack('<III',0,0,2),b'10GB'+struct.pack('<III',1,3,2)])
def test_rejects_truncated_or_empty_geometry(tmp_path,data):
    source=tmp_path/'117674.g'
    source.write_bytes(data)
    with pytest.raises(ValueError):
        ldd_source._read(source)
