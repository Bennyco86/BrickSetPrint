import pytest

from backend.core import workflow
from backend.tests.test_workflow import PARTS, service


@pytest.mark.parametrize("network_error", [False, True])
def test_negative_lookup_preserves_prepared_library(service, monkeypatch, network_error):
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    service.build_library("100-1")
    before = service.snapshot("100-1")

    def fetch(*args):
        if network_error:
            raise TimeoutError("test timeout")
        return False

    def rebuild(*args):
        pytest.fail("A negative source lookup must not rebuild the library")

    monkeypatch.setattr(workflow, "fetch_unofficial", fetch)
    monkeypatch.setattr(service, "build_library", rebuild)
    result = service.find_sources("100-1")
    after = service.snapshot("100-1")
    assert after["rows"] == before["rows"]
    assert after["metrics"] == before["metrics"]
    assert result["metrics"]["found_part_ids"] == 0
    assert after["source_search"]["attempted_ids"]
    assert bool(after["source_search"]["failed_ids"]) is network_error
    assert ("Could not complete" in result["message"]) is network_error
    assert ("has no matching model" in result["message"]) is not network_error


def test_open_custom_folder_uses_set_directory(service):
    launched = []
    result = service.open_target("100-1", "custom", launch=launched.append)
    expected = service.directory("100-1") / "custom"
    assert expected.is_dir()
    assert launched == [["explorer.exe", str(expected)]]
    assert str(expected) in result
