"""New shapes are converted many per LDView run; misses fall back to one at a time."""
from pathlib import Path

from backend.core import stl_processing
from backend.core.stl_processing import STLConverter


def make_converter(tmp_path, monkeypatch, fail_batch=False, skip=()):
    converter = STLConverter.__new__(STLConverter)
    converter.cache_dir = tmp_path / "cache"
    converter.cache_dir.mkdir()
    parts_dir = tmp_path / "parts"
    parts_dir.mkdir()
    runs = []

    class FakeLDView:
        ldraw_library_path = tmp_path

        def _find_part_file(self, part):
            path = parts_dir / f"{part}.dat"
            path.write_text("0 part\n")
            return path

        def _run(self, args, timeout):
            runs.append(args)
            if fail_batch:
                raise RuntimeError("LDView crashed")
            out = Path(next(a for a in args if a.startswith("-ExportsDir=")).split("=", 1)[1])
            for arg in args:
                if arg.endswith(".dat") and Path(arg).stem not in skip:
                    (out / (Path(arg).stem + ".stl")).write_text("solid x\nendsolid x\n")

        def _scale_stl_file(self, source, target, scale_factor):
            Path(target).write_bytes(Path(source).read_bytes())
            return True

    class FakeOrienter:
        def apply_absolute_rotation(self, *args):
            return True

    converter.converter, converter.orienter = FakeLDView(), FakeOrienter()
    monkeypatch.setattr(stl_processing, "get_ldview_quality_key", lambda: "q1")
    return converter, runs


def test_many_parts_per_ldview_run(tmp_path, monkeypatch):
    converter, runs = make_converter(tmp_path, monkeypatch)
    parts = [f"p{n}" for n in range(85)]
    assert converter.prefetch(parts, scale_factor=10.0) == 85
    assert len(runs) == 3                                   # 40 + 40 + 5, not 85 separate runs
    assert len(list(converter.cache_dir.glob("*.stl"))) == 85
    assert converter.prefetch(parts, scale_factor=10.0) == 0 and len(runs) == 3   # cached: LDView not started


def test_misses_and_failed_batches_are_left_for_the_single_path(tmp_path, monkeypatch):
    converter, _ = make_converter(tmp_path, monkeypatch, skip={"p2"})
    assert converter.prefetch(["p1", "p2", "p3"], scale_factor=10.0) == 2     # p2 is left for the one-at-a-time path
    failing = tmp_path / "failing"
    failing.mkdir()
    converter, _ = make_converter(failing, monkeypatch, fail_batch=True)
    assert converter.prefetch(["p1"], scale_factor=10.0) == 0                  # a crashed batch is not fatal
