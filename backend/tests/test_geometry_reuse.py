import pytest

from backend.core import workflow
from backend.tests.test_workflow import service


def parts():
    return [dict(part_num='5711', name='Right wedge', color=color, color_rgb=rgb, quantity=quantity,
                 is_spare=False, ldraw_ids=[], external_ids={})
            for color, rgb, quantity in [('Black','05131D',2),('Dark Brown','352100',3)]]


def test_matching_filename_fills_missing_mapping_for_every_colour(service, monkeypatch, tmp_path):
    source = tmp_path/'5711.dat'
    source.write_text('0 =Right wedge\n0 Name: 5711.dat\n')
    resolver = type('Resolver', (), {'_find_part_file':lambda self, part: source if part=='5711' else None})()
    monkeypatch.setattr(workflow,'LDViewConverter',lambda *_:resolver)
    data=service.make_inventory('100-1',{'name':'Test','num_parts':5},parts())
    assert all(row['ldraw_id']=='5711' for row in data['rows'])
    assert all(row['mapping_method']=='matching_part_id_review' for row in data['rows'])
    assert all('Verify the mould' in row['reason'] for row in data['rows'])
    assert data['metrics']['unique_geometry_mappings']==1
    assert data['metrics']['mapped_pieces']==5
    service.persist(data)
    mesh = tmp_path/'shape.stl'
    mesh.write_bytes(b'solid test\nendsolid test\n')
    service.converter.get_or_convert_stl=lambda part,**kwargs: mesh
    service.build_library('100-1')
    result=service.snapshot('100-1')
    assert {row['stl_file'] for row in result['rows']}=={'stl/5711.stl'}
    assert [(r['colour'],r['colour_rgb'],r['quantity']) for r in result['rows']]==[('Black','05131D',2),('Dark Brown','352100',3)]
    assert all('Verify the mould' in row['reason'] for row in result['rows'])
    fresh=service.make_inventory('100-1',{'name':'Test','num_parts':5},parts())
    service._keep_prepared(fresh,result)
    assert all('Verify the mould' in row['reason'] for row in fresh['rows'])


def test_does_not_guess_another_part_from_a_similar_name(service):
    data=service.make_inventory('100-1',{'name':'Test','num_parts':1},[
        dict(part_num='99999',name='Brick 2 x 4',quantity=1,color='Red',ldraw_ids=[])])
    assert data['rows'][0]['ldraw_id'] is None  # 3001 exists, but has a different identity


def test_reuses_same_part_mapping_from_another_colour(service):
    rows = [dict(part_num='rebrickable_alias', name='Same mould', color='Red', quantity=2, ldraw_ids=['3001']),
            dict(part_num='rebrickable_alias', name='Same mould', color='Blue', quantity=3, ldraw_ids=[])]
    data = service.make_inventory('100-1', {'name':'Test','num_parts':5}, rows)
    assert [row['ldraw_id'] for row in data['rows']] == ['3001','3001']
    assert data['rows'][1]['mapping_method'] == 'same_part_other_colour'
    service.persist(data)
    service.build_library('100-1')
    assert service.converter.calls == ['3001']
    after=service.snapshot('100-1')
    assert after['metrics']['converted_pieces']==5
    assert [(r['colour'], r['quantity']) for r in after['rows']] == [('Red',2),('Blue',3)]


def test_alternate_lego_design_number_supplies_the_shape(service, monkeypatch, tmp_path):
    source = tmp_path / '28683.dat'
    source.write_text('0 Blade\n0 Name: 28683.dat\n')
    resolver = type('Resolver', (), {'_find_part_file': lambda self, part: source if part == '28683' else None})()
    monkeypatch.setattr(workflow, 'LDViewConverter', lambda *_: resolver)
    rows = [dict(part_num='23861', name='Blade', color='Trans-Orange', quantity=4, ldraw_ids=[],
                 external_ids={'BrickLink': ['23861'], 'LEGO': ['23861', '28683', '6133843'], 'Brickset': ['28683']}),
            dict(part_num='5483d', name='Helmet', color='Pearl Titanium', quantity=3, ldraw_ids=[],
                 external_ids={'BrickLink': ['5483a']})]
    data = service.make_inventory('100-1', {'name': 'Test', 'num_parts': 7}, rows)
    blade, helmet = data['rows']
    assert blade['ldraw_id'] == '28683' and blade['mapping_method'] == 'alternate_number_review'
    assert 'Verify the mould' in blade['reason']
    assert helmet['ldraw_id'] is None           # BrickLink letters are not trusted as the same variant
    assert workflow.alternate_numbers(rows[0]['external_ids'], '23861') == ['28683']


def _write_ldd_box(folder, part_id):
    import struct
    import numpy as np
    import trimesh
    box = trimesh.creation.box((0.8, 0.96, 1.6))          # LDD units: centimetres, Y up
    folder.mkdir(parents=True, exist_ok=True)
    points = np.asarray(box.vertices, '<f4'); normals = np.asarray(box.vertex_normals, '<f4')
    faces = np.asarray(box.faces, '<u4')
    (folder / f'{part_id}.g').write_bytes(b'10GB' + struct.pack('<III', len(points), faces.size, 2)
                                         + points.tobytes() + normals.tobytes() + faces.tobytes())


def test_ldd_library_supplies_a_shape_ldraw_does_not_have(service):
    from backend.core import ldd_source
    _write_ldd_box(service.ldd_library / 'Primitives' / 'LOD0', '117674')
    mesh = ldd_source.load(service.ldd_library, '117674')
    assert mesh.is_watertight and [round(float(v), 1) for v in mesh.extents] == [8.0, 16.0, 9.6]   # mm, Z up
    assert ldd_source.find(service.ldd_library, '../117674') == [] and ldd_source.find(service.ldd_library, '555') == []
    rows = [dict(part_num='117674pr0001', name='Face with print', color='Warm Tan', color_rgb='CCA373',
                 quantity=1, ldraw_ids=[], external_ids={'LEGO': ['117535']})]
    data = service.make_inventory('100-1', {'name': 'Test', 'num_parts': 1}, rows)
    row = data['rows'][0]
    assert (row['ldraw_id'], row['geometry_source'], row['mapping_method']) == ('117674', 'ldd', 'ldd_library')
    assert row['plain_shape_substitute'] is True and row['conversion_status'] == 'mapped_plain_shape'
    service.persist(data)
    service.build_library('100-1')
    after = service.snapshot('100-1')['rows'][0]
    assert after['stl_file'] == 'stl/117674.stl' and after['watertight'] is True
    assert service.converter.calls == []                   # LDView is not asked for an LDD part
    assert service.snapshot('100-1')['metrics']['pieces_by_source']['ldd'] == 1
