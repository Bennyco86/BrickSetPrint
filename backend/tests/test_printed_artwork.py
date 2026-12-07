"""Printed-part artwork is opt-in: nothing downloads without the user's agreement."""
import pytest

from backend.core import printed_artwork


def test_refuses_without_agreement():
    with pytest.raises(ValueError):
        printed_artwork.start(False)
    assert printed_artwork.status()["state"] != "installing"


def test_not_installed_in_empty_folder(tmp_path):
    assert printed_artwork.installed(tmp_path) is False
    (tmp_path / "Primitives").mkdir()
    assert printed_artwork.installed(tmp_path) is True


def test_notice_names_the_lego_group():
    assert "LEGO Group" in printed_artwork.NOTICE and "personal" in printed_artwork.NOTICE
