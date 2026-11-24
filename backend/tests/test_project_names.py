from pathlib import Path

import pytest

from backend.core.workflow import project_filename
from backend.tests.test_workflow import service


def test_default_names_identify_set_and_split_part():
    assert project_filename('71043-1', 'Hogwarts Castle', 1, 3) == '71043-1 Hogwarts Castle - part 1 of 3.3mf'
    assert project_filename('43015-1', 'Lionel Messi', 1, 1) == '43015-1 Lionel Messi.3mf'


def test_names_remove_windows_path_characters_and_keep_unicode():
    name = project_filename('10333-1', 'The Lord of the Rings: Barad-dûr / Test?', 2, 2)
    assert 'Barad-dûr' in name and all(c not in name for c in '<>:"/\\|?*')
    assert len(project_filename('100-1', 'x'*1000, 1, 3)) < 130


def test_downloads_and_bambu_open_use_generated_filename(service, tmp_path, monkeypatch):
    data = service.make_inventory('100-1', {'name': 'A Set', 'num_parts': 0}, [])
    data['set_project_files'] = ['100-1 A Set - part 1 of 2.3mf', '100-1 A Set - part 2 of 2.3mf']
    service.persist(data)
    for name in data['set_project_files']:
        (service.directory('100-1') / name).write_bytes(b'project')
    studio = tmp_path/'Programs'/'Bambu Studio'/'bambu-studio.exe'
    studio.parent.mkdir(parents=True)
    studio.write_bytes(b'')
    monkeypatch.setenv('ProgramFiles', str(tmp_path/'Programs'))
    calls=[]
    service.open_target('100-1', 'bambu', calls.append, part=2)
    assert Path(calls[0][1]).name == data['set_project_files'][1]
    with pytest.raises(ValueError):
        service.download('100-1', '../other.3mf')
    # A missing first file must not relabel part 2 as part 1.
    (service.directory('100-1') / data['set_project_files'][0]).unlink()
    assert 'set_project' not in service.files('100-1')
    assert 'set_project_2' in service.files('100-1')
