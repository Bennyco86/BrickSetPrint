"""Auditable inventory -> local library -> small calibration workflow.

Library exports remain raw review-required meshes. Nothing here arranges a full set.
"""
import asyncio
import copy
import csv
import io
import json
import logging
import os
import re
import shutil
import threading
import uuid
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

import aiohttp

from backend.config import settings
from backend.api.integrations.rebrickable import RebrickableClient
from backend.core.ldview_converter import LDViewConverter
from backend.core import ldd_source
from backend.core.instructions import MAX_BOOKLETS, MANIFEST, fetch_official_instructions
from backend.core.part_sources import SOURCES, fetch_unofficial, source_of
from backend.core.stl_processing import STLConverter

PART_NAMES = [f"set-plates-part{n}.3mf" for n in range(2, 10)]   # sets bigger than one Bambu project
INSTRUCTION_NAMES = [f"instructions-{n}.pdf" for n in range(1, MAX_BOOKLETS + 1)]
MAX_PDF_BYTES = 250_000_000
logger = logging.getLogger(__name__)
SET_RE = re.compile(r"[0-9]{1,12}-[0-9]{1,4}\Z")
PART_RE = re.compile(r"[A-Za-z0-9_-]{1,120}\Z")
DOWNLOADS = {"inventory.csv", "missing_parts.csv", "inventory.json", "library.zip",
             "report.md", "calibration.3mf", "calibration-report.json", "calibration-stl.zip",
             "set-plates.3mf", "set-plates.md", *INSTRUCTION_NAMES, *PART_NAMES}
CSV_FIELDS = ["part_id", "name", "colour", "colour_rgb", "colour_id", "quantity", "is_spare",
              "ldraw_id", "ldraw_ids", "external_ids", "lego_element_id", "decorated", "plain_shape_substitute",
              "geometry_source", "mapping_method", "watertight", "conversion_status", "reason", "stl_file"]
REVIEW = "Raw LDraw surface mesh, not a closed solid: it could not be repaired exactly. It usually still slices; check it in the slicer. Decorations are not reproduced."
CLOSED = "Closed solid. Not fit-tested: check orientation and fit; decorations are not reproduced."
PRINT_SUFFIX_RE = re.compile(r"(?:pr|pat|pb|p)[0-9]+[a-z0-9]*\Z", re.I)
PLAIN_REASON = "Printed version has no model; plain shape used. The print/decoration is NOT reproduced: add a sticker or paint, or buy the part."
ID_REASON = "Matched a local LDraw filename to the part ID without a supplied Rebrickable mapping. Verify the mould and any LDraw alias before printing."


REVIEW_METHODS = ("matching_part_id_review", "alternate_number_review")

# Slicers that read BrickGen's projects, plates and PDFs (Project tab -> Assembly Guide).
SLICERS = {"bambu": ("Bambu Studio", "Bambu Studio", "bambu-studio.exe", None),
           "orca": ("OrcaSlicer", "OrcaSlicer", "orca-slicer.exe", "OrcaSlicer.OrcaSlicer")}


def find_slicer(target: str) -> Optional[Path]:
    """The slicer's program: a normal install, or the Microsoft Store copy (OrcaSlicer)."""
    _, folder, exe, store_name = SLICERS[target]
    roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    candidates = [Path(r) / folder / exe for r in roots[:2] if r]
    if roots[2]:
        candidates.append(Path(roots[2]) / "Programs" / folder / exe)
    found = next((p for p in candidates if p.is_file()), None)
    if found is None and store_name and os.name == "nt":
        found = _store_app(store_name, exe)
    return found


def _store_app(package: str, exe: str) -> Optional[Path]:
    """Windows hides the Store apps folder from listing, so ask Windows where the package lives."""
    import subprocess
    try:
        location = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", f"(Get-AppxPackage -Name {package}).InstallLocation"],
            capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    path = Path(location[-1]) / exe if location else None
    return path if path and path.is_file() else None


def project_filename(set_num: str, set_name: str, part: int, total: int) -> str:
    """A readable Windows filename; the set number also prevents reserved device names."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', str(set_name))
    name = re.sub(r'\s+', ' ', name).strip(' .')[:90].rstrip(' .') or 'Set'
    suffix = f" - part {part} of {total}" if total > 1 else ""
    return f"{normalize_set_num(set_num)} {name}{suffix}.3mf"


def alternate_numbers(external_ids: dict, part_num: str) -> list:
    """Other design numbers LEGO uses for the same mould (Rebrickable lists them under LEGO/Brickset).
    Only plain design numbers: 7-digit element numbers are colour-specific, and BrickLink letter
    suffixes do not always mean the same variant as LDraw's."""
    numbers = []
    for source in ("LEGO", "Brickset"):
        for value in (external_ids or {}).get(source, []) or []:
            value = str(value)
            if value.isdigit() and 3 <= len(value) <= 6 and value != part_num and value not in numbers:
                numbers.append(value)
    return numbers


def print_reason(artwork: dict) -> str:
    second = [c for c in artwork["second_colours"]]
    text = (f"Printed in colour: artwork {artwork['decoration']} from the LDD library is "
            + ("projected onto the printed face" if artwork.get("projected") else "painted onto the shape")
            + " in Bambu Studio")
    if second:
        known = [c["name"] for c in second if c["name"]]
        text += (f"; moulded second colour: {', '.join(known)}" if known else "")
        if len(known) < len(second):
            text += "; one moulded colour is unknown and printed in the main colour"
    return text + ". Check it in the preview."


def normalize_set_num(value: str) -> str:
    value = value.strip()
    if value.isdigit():
        value += "-1"
    if not SET_RE.fullmatch(value):
        raise ValueError("Use a set number such as 43015-1")
    return value


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_json(path: Path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


class WorkflowService:
    def __init__(self, root: Optional[Path] = None, converter_factory: Callable = STLConverter):
        self.root = Path(root or (settings.cache_dir / "workflow")).resolve()
        self.converter_factory = converter_factory
        # LDD parts library: next to the LDraw library in the real app, inside the root when a root is given.
        self.ldd_library = (settings.ldraw_library_path.parent / "ldd") if root is None else self.root / "_ldd"
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="brickgen-workflow")
        self._jobs = {}
        self._active_job = None

    def directory(self, set_num: str) -> Path:
        return self.root / normalize_set_num(set_num)

    def snapshot(self, set_num: str):
        path = self.directory(set_num) / "inventory.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data["custom_folder"] = str(self.directory(set_num) / "custom")
        return data

    def project_files(self, set_num: str):
        directory = self.directory(set_num)
        data = self.snapshot(set_num) or {}
        names = data.get("set_project_files")
        manifest = directory / "set-project-files.json"
        if manifest.is_file():
            names = json.loads(manifest.read_text(encoding="utf-8")).get("files")
        if isinstance(names, list) and names:
            return [name for name in names if isinstance(name, str)
                    and '/' not in name and '\\' not in name and Path(name).suffix == '.3mf']
        # Compatibility for projects built before descriptive filenames were introduced.
        legacy = ["set-plates.3mf", *PART_NAMES]
        last = max((n for n, name in enumerate(legacy, 1) if (directory / name).is_file()), default=0)
        return legacy[:last]

    def files(self, set_num: str):
        directory = self.directory(set_num)
        labels = {"inventory": "inventory.csv", "missing": "missing_parts.csv", "report": "report.md",
                  "library": "library.zip", "calibration": "calibration.3mf",
                  "calibration_report": "calibration-report.json", "calibration_stl": "calibration-stl.zip",
                  "set_guide": "set-plates.md",
                  **{("set_project" if n == 1 else f"set_project_{n}"): name
                     for n, name in enumerate(self.project_files(set_num), 1)},
                  **{f"instructions_{n}": name for n, name in enumerate(INSTRUCTION_NAMES, 1)}}
        return {key: f"/api/workflow/download/{set_num}/{quote(name, safe='')}" for key, name in labels.items()
                if (directory / name).is_file()}

    def download(self, set_num: str, filename: str) -> Path:
        if filename not in DOWNLOADS and filename not in self.project_files(set_num):
            raise ValueError("Unknown workflow file")
        directory = self.directory(set_num).resolve()
        path = (directory / filename).resolve()
        if path.parent != directory or not path.is_file():
            raise FileNotFoundError(filename)
        return path

    def open_target(self, set_num: str, target: str, launch=None, part: int = 1) -> str:
        """Open the set's folder in Explorer, or its full-set file in Bambu Studio, on this computer."""
        import subprocess
        directory = self.directory(set_num)
        launch = launch or (lambda args: subprocess.Popen(args, close_fds=True))
        if target in {"folder", "custom"}:
            if target == "custom":
                directory = directory / "custom"
            directory.mkdir(parents=True, exist_ok=True)
            launch(["explorer.exe", str(directory)])
            return str(directory)
        if target in SLICERS:
            if not 1 <= int(part) <= 9:
                raise ValueError("Unknown part")
            projects = self.project_files(set_num)
            if int(part) > len(projects):
                raise ValueError("Build the full-set print file first" if part == 1 else f"There is no part {part} for this set")
            project = directory / projects[int(part) - 1]
            if not project.is_file():
                raise ValueError("Build the full-set print file first" if part == 1 else f"There is no part {part} for this set")
            slicer = find_slicer(target)
            if slicer is None:
                raise ValueError(f"{SLICERS[target][0]} was not found on this computer")
            launch([str(slicer), str(project)])
            return str(project)
        raise ValueError("Unknown thing to open")

    def add_instructions(self, set_num: str, chunks) -> str:
        """Save a building-instructions PDF the user supplied. Returns the stored name."""
        directory = self.directory(set_num)
        name = next((n for n in INSTRUCTION_NAMES if not (directory / n).is_file()), None)
        if name is None:
            raise ValueError(f"This set already has {MAX_BOOKLETS} instruction PDFs; remove one first")
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f".{name}.{uuid.uuid4().hex}.tmp"
        size = 0
        try:
            with temporary.open("wb") as handle:
                for chunk in chunks:
                    if not size and not chunk.startswith(b"%PDF"):
                        raise ValueError("That file is not a PDF")
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        raise ValueError("That PDF is larger than 250 MB")
                    handle.write(chunk)
            if not size:
                raise ValueError("That file is empty")
            os.replace(temporary, directory / name)
            (directory / MANIFEST).unlink(missing_ok=True)  # The user is managing this selection now.
        finally:
            temporary.unlink(missing_ok=True)
        return name

    def remove_instructions(self, set_num: str):
        for name in INSTRUCTION_NAMES:
            (self.directory(set_num) / name).unlink(missing_ok=True)
        (self.directory(set_num) / MANIFEST).unlink(missing_ok=True)

    def ensure_instructions(self, set_num: str):
        directory = self.directory(set_num)
        # Preserve manual booklets; automatic caches must pass the completeness/hash check.
        manual = [directory / name for name in INSTRUCTION_NAMES if (directory / name).is_file()]
        if manual and not (directory / MANIFEST).exists():
            return manual
        return fetch_official_instructions(set_num, directory)

    async def inventory(self, set_num: str, refresh: bool = False, client=None):
        set_num = normalize_set_num(set_num)
        cached = self.snapshot(set_num)
        if cached and not refresh:
            cached["files"] = self.files(set_num)
            return cached
        with self._lock:
            if self._active_job and self._jobs[self._active_job]["set_num"] == set_num:
                raise RuntimeError("Wait for the current workflow job before refreshing its inventory")
        client = client or RebrickableClient()
        # Retry only transient transport/server failures. Credentials never enter messages.
        async def retry(call):
            for attempt in range(3):
                try:
                    return await call()
                except (aiohttp.ClientError, asyncio.TimeoutError) as error:
                    status = getattr(error, "status", None)
                    if attempt == 2 or (status and status < 500 and status != 429):
                        raise RuntimeError("Rebrickable request failed; check the API key, set number and connection") from None
                    await asyncio.sleep(0.5 * (2 ** attempt))
        detail = await retry(lambda: client._make_request(f"sets/{set_num}/"))
        parts = await retry(lambda: client.get_set_parts(set_num))
        data = self.make_inventory(set_num, detail, parts)
        self._keep_prepared(data, cached)
        self.persist(data)
        data["files"] = self.files(set_num)
        return data

    def _keep_prepared(self, data, previous):
        """Re-checking the inventory must not throw away shapes that are already prepared."""
        if not previous:
            return
        directory = self.directory(data["set_num"])
        done = {r["ldraw_id"]: r for r in previous["rows"]
                if r.get("stl_file") and r["conversion_status"] == "converted_review_required"
                and (directory / r["stl_file"]).is_file()}
        for row in data["rows"]:
            old = done.get(row["ldraw_id"])
            if old and old.get("geometry_source") == row["geometry_source"]:
                note = CLOSED if old.get("watertight") is True else REVIEW
                row.update(conversion_status="converted_review_required", stl_file=old["stl_file"],
                           watertight=old.get("watertight", ""),
                           reason=self._geometry_reason(row, note))
        def bill(rows):
            return sorted((r['part_id'], r['colour_rgb'], r['quantity'], str(r['ldraw_id']), bool(r.get('stl_file')), r['is_spare']) for r in rows)
        data["set_project_files"] = previous.get("set_project_files", [])
        data["whole_set_3mf_generated"] = (bool(previous.get("whole_set_3mf_generated"))
                                                and bill(data["rows"]) == bill(previous["rows"])
                                                and any((directory / n).is_file() for n in self.project_files(data['set_num'])))
        data["metrics"] = self.metrics(data)

    def make_inventory(self, set_num: str, detail: dict, parts: list) -> dict:
        set_num = normalize_set_num(set_num)
        resolver = LDViewConverter(settings.ldraw_library_path)
        mappings_by_part = {}
        for original in parts:
            provided = original.get("ldraw_ids") or original.get("external_ids", {}).get("LDraw", [])
            if not provided and original.get("ldraw_id"):
                provided = [original["ldraw_id"]]
            mappings_by_part.setdefault(str(original.get("part_num", "")), []).extend(provided)
        rows = []
        for original in parts:
            part_num = str(original.get("part_num", ""))
            candidates = original.get("ldraw_ids") or original.get("external_ids", {}).get("LDraw", [])
            if not candidates and original.get("ldraw_id"):
                candidates = [original["ldraw_id"]]
            candidates = list(dict.fromkeys(str(p).removesuffix(".dat") for p in candidates))
            own_candidates = set(candidates)
            candidates = list(dict.fromkeys([*candidates, *(str(p).removesuffix(".dat") for p in mappings_by_part.get(part_num, []))]))
            safe_candidates = [p for p in candidates if PART_RE.fullmatch(p)]
            chosen = next((p for p in safe_candidates if resolver._find_part_file(p)), None)
            method = "supplied_mapping" if chosen else ""
            if chosen and chosen not in own_candidates:
                method = "same_part_other_colour"
            # Geometry is independent of inventory colour. An exact filename is a
            # useful candidate when a new mould has not yet received an external mapping.
            if not chosen and PART_RE.fullmatch(part_num) and resolver._find_part_file(part_num):
                chosen, method = part_num, "matching_part_id_review"
            if not chosen:
                # The same mould is sometimes filed under another LEGO design number (23861 / 28683).
                chosen = next((p for p in alternate_numbers(original.get("external_ids", {}), part_num)
                               if resolver._find_part_file(p)), None)
                if chosen:
                    method = "alternate_number_review"
            plain = False
            if not chosen:
                # Printed/decorated IDs (3069bpr0228, 8181p01): fall back to the plain mould, flagged.
                bases = [PRINT_SUFFIX_RE.sub("", p) for p in [part_num, *safe_candidates]]
                chosen = next((b for b, p in zip(bases, [part_num, *safe_candidates])
                               if b != p and PART_RE.fullmatch(b) and resolver._find_part_file(b)), None)
                plain = bool(chosen)
                if plain:
                    method = "plain_shape_substitute"
            from_ldd = False
            if not chosen:
                # Last library to try: LDD geometry, for parts LDraw does not have (exact number first,
                # then LEGO's other numbers, then the plain mould of a printed part).
                plain_id = PRINT_SUFFIX_RE.sub("", part_num)
                options = [(part_num, False), *((n, False) for n in alternate_numbers(original.get("external_ids", {}), part_num))]
                if plain_id != part_num:
                    options.append((plain_id, True))
                for candidate, is_plain in options:
                    if ldd_source.find(self.ldd_library, candidate):
                        chosen, plain, from_ldd, method = candidate.lower(), is_plain, True, "ldd_library"
                        break
            artwork = ldd_source.find_print(self.ldd_library, part_num, original.get("external_ids", {}))
            if artwork and not chosen:
                chosen, from_ldd, method = artwork["shape"], True, "ldd_library"
            if not artwork and chosen:
                # Artwork without an artwork surface: lay it onto the printed face of the plain shape.
                decoration = ldd_source.find_artwork(self.ldd_library, part_num, original.get("external_ids", {}))
                if decoration:
                    artwork = {"shape": chosen, "decoration": decoration, "projected": True,
                               "material_slots": [0], "second_colours": []}
            source = "ldd" if from_ldd else (source_of(resolver._find_part_file(chosen)) if chosen else "")
            if PART_RE.fullmatch(part_num) and (self.directory(set_num) / "custom" / f"{part_num}.stl").is_file():
                chosen, plain, source = part_num, False, "custom"      # the user's own file wins
                method = "custom_part_id"
            if artwork and chosen:
                plain = False
                status, reason = "mapped_available", print_reason(artwork)
            elif plain:
                status, reason = "mapped_plain_shape", PLAIN_REASON
            elif chosen:
                status, reason = "mapped_available", ID_REASON if method in REVIEW_METHODS else "Local geometry is available; conversion has not been requested"
            elif not candidates:
                status, reason = "no_ldraw_mapping", "Rebrickable supplied no LDraw mapping; obtain a verified mould/decorated model or buy the part"
            else:
                status, reason = "mapped_file_missing", "Supplied LDraw IDs are absent from the local official library; check an official update or verify an unofficial model"
            quantity = int(original.get("quantity", 0))
            if quantity < 0:
                raise ValueError("Inventory quantity must be non-negative")
            colour = str(original.get("color", ""))
            rgb = str(original.get("color_rgb", ""))
            row = {"part_id": part_num, "part_num": part_num, "name": str(original.get("name", "")),
                   "colour": colour, "color": colour, "colour_rgb": rgb, "color_rgb": rgb,
                   "colour_id": original.get("color_id"), "quantity": quantity,
                   "is_spare": bool(original.get("is_spare", False)), "ldraw_ids": candidates,
                   "ldraw_id": chosen, "external_ids": copy.deepcopy(original.get("external_ids", {})),
                   "lego_element_id": original.get("element_id"), "conversion_status": status,
                   "reason": reason, "stl_file": "", "raw_mesh_review_required": True,
                   "geometry_source": source, "watertight": "",
                   "mapping_method": method,
                   "plain_shape_substitute": plain,
                   "print_artwork": artwork if artwork and chosen else None,
                   "decorated": bool(re.search(r"print|pattern|sticker|decal|decorat", str(original.get("name", "")), re.I))}
            rows.append(row)
        data = {"set_num": set_num, "set_name": detail.get("name", set_num),
                "rebrickable_piece_count": detail.get("num_parts"),
                "official_expected_pieces": 958 if set_num == "43015-1" else None,
                "fetched_at": datetime.now(timezone.utc).isoformat(), "rows": rows,
                "whole_set_3mf_generated": False,
                "warnings": ["Inventory and quantities do not describe an assembled model.",
                             "Mapped or converted geometry is not proof of printability or LEGO fit.",
                             "Decorations and special moulds require individual review; filename matches and LDraw aliases need mould verification.",
                             "One mesh is reused for every colour of the same part; each 3MF instance keeps its inventory colour. Recolouring does not recreate printed artwork.",
                             "Inventory colours are labels, not AMS spool assignments.",
                             "Only supplied alternate external IDs are retained; alternate-ID completeness is not asserted."]}
        data["metrics"] = self.metrics(data)
        return data

    @staticmethod
    def metrics(data):
        rows = data["rows"]
        regular = [r for r in rows if not r["is_spare"]]
        mapped = [r for r in regular if r["ldraw_id"]]
        converted = [r for r in regular if r["conversion_status"] == "converted_review_required"]
        missing = [r for r in regular if not r["ldraw_id"] or r["conversion_status"] == "conversion_failed"]
        expected = data.get("official_expected_pieces") or data.get("rebrickable_piece_count")
        total = sum(r["quantity"] for r in regular)
        return {"inventory_rows": len(rows), "total_pieces": total,
                "inventory_total_pieces": sum(r["quantity"] for r in rows),
                "spare_pieces": sum(r["quantity"] for r in rows if r["is_spare"]),
                "unique_part_ids": len({r["part_id"] for r in regular}),
                "mapped_pieces": sum(r["quantity"] for r in mapped),
                "mapped_part_ids": len({r["part_id"] for r in mapped}),
                "unique_geometry_mappings": len({r["ldraw_id"] for r in mapped}),
                "converted_pieces": sum(r["quantity"] for r in converted),
                "converted_part_ids": len({r["part_id"] for r in converted}),
                "missing_pieces": sum(r["quantity"] for r in missing),
                "missing_part_ids": len({r["part_id"] for r in missing}),
                "plain_shape_pieces": sum(r["quantity"] for r in regular if r.get("plain_shape_substitute")),
                "painted_pieces": sum(r["quantity"] for r in regular if r.get("print_artwork") and r.get("ldraw_id")),
                "watertight_pieces": sum(r["quantity"] for r in converted if r.get("watertight") is True),
                "pieces_by_source": {key: sum(r["quantity"] for r in mapped if r.get("geometry_source") == key)
                                     for key in SOURCES},
                "expected_pieces": expected, "reconciled": total == expected if expected is not None else None}

    def persist(self, data):
        data = copy.deepcopy(data)
        data.pop("files", None)
        data["metrics"] = self.metrics(data)
        directory = self.directory(data["set_num"])
        for name, rows in (("inventory.csv", data["rows"]),
                           ("missing_parts.csv", [r for r in data["rows"] if not r["ldraw_id"] or r["conversion_status"] == "conversion_failed"])):
            out = io.StringIO(newline="")
            writer = csv.DictWriter(out, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                csv_row = dict(row)
                for key in ("ldraw_ids", "external_ids"):
                    csv_row[key] = json.dumps(csv_row[key], ensure_ascii=False)
                writer.writerow(csv_row)
            atomic_write(directory / name, out.getvalue().encode("utf-8-sig"))
        atomic_json(directory / "inventory.json", data)
        m = data["metrics"]
        report = (f"# {data['set_num']} — {data['set_name']}\n\n"
                  f"Inventory: {m['total_pieces']} regular pieces; {m['spare_pieces']} spares; "
                  f"{m['unique_part_ids']} unique part IDs in {m['inventory_rows']} colour/part rows.\n\n"
                  f"Expected piece count: {m['expected_pieces']}; reconciled: {m['reconciled']}. "
                  f"Rebrickable set record: {data.get('rebrickable_piece_count')}.\n\n"
                  f"Local geometry mappings (including flagged filename matches and plain shapes): {m['mapped_pieces']} pieces / {m['mapped_part_ids']} part IDs. "
                  f"Converted: {m['converted_pieces']} pieces / {m['converted_part_ids']} part IDs. "
                  f"Missing/failed: {m['missing_pieces']} pieces / {m['missing_part_ids']} part IDs.\n\n"
                  f"Closed (watertight) solids: {m['watertight_pieces']} of {m['converted_pieces']} converted pieces; the rest are raw "
                  "LDraw surfaces that could not be repaired exactly. Sources: " +
                  ", ".join(f"{SOURCES[k]} {v}" for k, v in m["pieces_by_source"].items() if v) + ". "
                  "Converted does not mean fitted, oriented for every part, or visually faithful to decorations. " +
                  ("Whole-set 3MF projects named with the set number and name were generated from these meshes; see set-plates.md.\n\n"
                   if data.get("whole_set_3mf_generated") else "No whole-set 3MF or print job was generated.\n\n") +
                  "\n".join(f"- {w}" for w in data["warnings"]) +
                  "\n\nLDraw source: https://library.ldraw.org/ (official library and unofficial parts tracker) — retain part author and licence attribution. "
                  "Rebrickable inventory: https://rebrickable.com/api/. Private evaluation; no proprietary CAD is bundled.\n")
        atomic_write(directory / "report.md", report.encode("utf-8"))

    def _update_job(self, job_id, **values):
        with self._lock:
            self._jobs[job_id].update(values)

    def job(self, job_id):
        with self._lock:
            if job_id not in self._jobs:
                raise KeyError(job_id)
            return copy.deepcopy(self._jobs[job_id])

    def last_job(self, set_num):
        with self._lock:
            selected = [j for j in self._jobs.values() if j["set_num"] == set_num]
            return copy.deepcopy(selected[-1]) if selected else None

    def start(self, set_num: str, kind: str):
        set_num = normalize_set_num(set_num)
        if kind not in {"library", "calibration", "set", "sources"}:
            raise ValueError("Unknown workflow job")
        if kind in {"library", "set", "sources"} and self.snapshot(set_num) is None:
            raise ValueError("Fetch inventory before building its library")
        if kind == "set" and not any(r["stl_file"] for r in self.snapshot(set_num)["rows"]):
            raise ValueError("Prepare the part library before the full-set project")
        with self._lock:
            if self._active_job is not None:
                raise RuntimeError("A workflow conversion is already running; wait for it to finish")
            job_id = uuid.uuid4().hex
            job = {"job_id": job_id, "set_num": set_num, "kind": kind, "state": "queued",
                   "status": "queued", "progress": 0, "completed": 0, "total": 0,
                   "current_part": None, "message": "Waiting for the local worker", "files": {}}
            self._jobs[job_id] = job
            self._active_job = job_id
            self._executor.submit(self._run, job_id)
            return copy.deepcopy(job)

    def _run(self, job_id):
        try:
            job = self.job(job_id)
            self._update_job(job_id, state="running", status="running", message="Processing locally")
            if job["kind"] == "library":
                result = self.build_library(job["set_num"], job_id)
            elif job["kind"] == "set":
                result = self.build_set_project(job["set_num"])
            elif job["kind"] == "sources":
                result = self.find_sources(job["set_num"], job_id)
            else:
                result = self.build_calibration(job["set_num"])
            self._update_job(job_id, state="completed", status="completed", progress=100,
                             message=result.pop("message", "Finished; review the report before printing"), result=result,
                             files=self.files(job["set_num"]))
        except ValueError as error:
            # Our own checks raise ValueError with a message meant for the user.
            logger.warning("Workflow job failed: %s", error)
            self._update_job(job_id, state="failed", status="failed", message=str(error)[:300])
        except Exception as error:
            # Converter/API errors can contain environment details. Keep UI diagnostics bounded.
            logger.exception("Workflow job failed (%s)", type(error).__name__)
            self._update_job(job_id, state="failed", status="failed",
                             message=f"Preparation failed ({type(error).__name__}); see cache/server.stderr.log for details")
        finally:
            with self._lock:
                self._active_job = None

    def build_library(self, set_num: str, job_id=None):
        data = self.snapshot(set_num)
        if data is None:
            raise ValueError("Fetch inventory first")
        converter = self.converter_factory()
        directory = self.directory(set_num)
        (directory / "stl").mkdir(parents=True, exist_ok=True)
        groups = sorted({r["ldraw_id"] for r in data["rows"] if r["ldraw_id"]})
        if job_id:
            self._update_job(job_id, total=len(groups))
        results, closed, todo = {}, {}, {}
        custom = {r["ldraw_id"] for r in data["rows"] if r.get("geometry_source") == "custom"}
        from_ldd = {r["ldraw_id"] for r in data["rows"] if r.get("geometry_source") == "ldd"}
        if hasattr(converter, "prefetch"):
            # New shapes are converted many per LDView run first; the loop below then finds them cached.
            def report(finished, total):
                if job_id:
                    self._update_job(job_id, message=f"Converting new shapes: {finished} of {total}",
                                     progress=int(60 * finished / max(1, total)))
            try:
                converter.prefetch([p for p in groups if p not in custom and p not in from_ldd], scale_factor=10.0,
                                   rotation_enabled=True, rotation_x=-90.0, rotation_y=0.0, rotation_z=0.0, progress=report)
            except Exception as error:
                logger.warning("Batch conversion skipped: %s", type(error).__name__)
        for number, part in enumerate(groups, 1):
            if job_id:
                self._update_job(job_id, current_part=part, completed=number-1,
                                 progress=int(100*(number-1)/max(1,len(groups))))
            try:
                if part in custom:
                    source = directory / "custom" / f"{part}.stl"      # used as supplied: millimetres, studs up
                elif part in from_ldd:
                    source = ldd_source.export_stl(self.ldd_library, part, directory / "ldd" / f"{part}.stl")
                else:
                    source = converter.get_or_convert_stl(part, scale_factor=10.0,
                        rotation_enabled=True, rotation_x=-90.0, rotation_y=0.0, rotation_z=0.0)
                if not source or not Path(source).is_file():
                    results[part] = False
                    continue
                target = directory / "stl" / f"{part}.stl"
                results[part] = True
                reused = None if part in custom else self._reuse_repair(part, Path(source), target)
                if reused is None:
                    atomic_write(target, Path(source).read_bytes())
                    todo[part] = (Path(source), target)
                else:
                    closed[part] = reused
            except Exception:
                results[part] = False
        closed.update(self._repair_all(todo, custom, job_id))
        for row in data["rows"]:
            part = row["ldraw_id"]
            if not part:
                continue
            if results.get(part):
                note = CLOSED if closed.get(part) else REVIEW
                reason = self._geometry_reason(row, note)
                row.update(conversion_status="converted_review_required", reason=reason, stl_file=f"stl/{part}.stl",
                           watertight=bool(closed.get(part)))
            else:
                row.update(conversion_status="conversion_failed", reason="LDView export failed; inspect the mapped file and converter diagnostics", stl_file="")
        data["metrics"] = self.metrics(data)
        self.persist(data)
        archive = directory / f".library.{uuid.uuid4().hex}.tmp"
        try:
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                for part, available in results.items():
                    if available:
                        zf.write(directory / "stl" / f"{part}.stl", f"stl/{part}.stl")
                for name in ("inventory.csv", "missing_parts.csv", "report.md"):
                    zf.write(directory / name, name)
                zf.writestr("README.txt", "One mesh per part shape. Quantities, colours, source and whether each mesh is a closed (watertight) solid are in inventory.csv. Nothing here is fit-tested.\n")
            os.replace(archive, directory / "library.zip")
        finally:
            archive.unlink(missing_ok=True)
        if job_id:
            self._update_job(job_id, completed=len(groups))
        return {"metrics": data["metrics"], "files": self.files(set_num)}

    @staticmethod
    def _geometry_reason(row, note):
        if row.get("print_artwork"):
            note = note.replace(" decorations are not reproduced.", "").replace(" Decorations are not reproduced.", "")
            return f"{print_reason(row['print_artwork'])} {note}"
        if row.get("plain_shape_substitute"):
            return f"{PLAIN_REASON} {note}"
        if row.get("mapping_method") in REVIEW_METHODS:
            return f"{ID_REASON} {note}"
        return note

    @staticmethod
    def _stamp(source: Path):
        from backend.core.mesh_repair import REPAIR_VERSION
        stat = source.stat()
        return [stat.st_size, stat.st_mtime_ns, REPAIR_VERSION]

    def _reuse_repair(self, part: str, source: Path, target: Path):
        """Copy a shape repaired earlier (any set) if its source is unchanged. None when there is none."""
        store = self.root / "_repaired"
        try:
            info = json.loads((store / f"{part}.json").read_text(encoding="utf-8"))
            if info["stamp"] != self._stamp(source):
                return None
            atomic_write(target, (store / f"{part}.stl").read_bytes())
            return bool(info["watertight"])
        except (OSError, ValueError, KeyError):
            return None

    def _repair_all(self, todo: dict, custom: set, job_id=None) -> dict:
        """Close the new shapes, several at once, and remember the results for next time."""
        from backend.core.mesh_repair import repair_file
        paths = {part: str(target) for part, (_, target) in todo.items()}
        closed = {}
        if len(paths) > 8:                       # worth starting worker processes
            try:
                workers = max(1, min(8, (os.cpu_count() or 2) - 1))
                with ProcessPoolExecutor(max_workers=workers) as pool:
                    for number, (part, ok) in enumerate(zip(paths, pool.map(repair_file, paths.values(), chunksize=2)), 1):
                        closed[part] = ok
                        if job_id:
                            self._update_job(job_id, current_part=part, message=f"Closing shapes into solids: {number} of {len(paths)}")
            except Exception:
                pass                             # fall back to one at a time below
        for part, path in paths.items():
            if part not in closed:
                closed[part] = repair_file(path)
        store = self.root / "_repaired"
        for part, (source, target) in todo.items():
            if part in custom:
                continue
            try:
                atomic_write(store / f"{part}.stl", target.read_bytes())
                atomic_json(store / f"{part}.json", {"stamp": self._stamp(source), "watertight": closed[part]})
            except OSError:
                pass
        return closed

    @staticmethod
    def _close_mesh(path: Path) -> bool:
        """Repair the STL in place when it can be closed exactly. True when it is a closed solid."""
        import trimesh
        from backend.core.mesh_repair import make_watertight
        try:
            mesh = trimesh.load_mesh(path, process=True)
            repaired, detail = make_watertight(mesh)
            if detail["watertight"] and repaired is not mesh:
                atomic_write(path, repaired.export(file_type="stl"))
            return bool(detail["watertight"])
        except Exception:
            return False

    def find_sources(self, set_num: str, job_id=None):
        """Look for still-missing shapes in the other sources, then rebuild the library."""
        data = self.snapshot(set_num)
        if data is None:
            raise ValueError("Fetch inventory first")
        parts = [{"part_num": r["part_num"], "name": r["name"], "quantity": r["quantity"], "color": r["color"],
                  "color_rgb": r["color_rgb"], "color_id": r["colour_id"], "external_ids": r["external_ids"],
                  "ldraw_ids": r["ldraw_ids"], "element_id": r["lego_element_id"], "is_spare": r["is_spare"]}
                 for r in data["rows"]]
        local = self.make_inventory(set_num, {"name": data["set_name"], "num_parts": data["rebrickable_piece_count"]}, parts)
        self._keep_prepared(local, data)
        previous = {r["part_id"]: r for r in data["rows"]}
        local_ids = sorted({r["part_id"] for r in local["rows"] if r["ldraw_id"]
                            and not previous[r["part_id"]]["ldraw_id"]})
        wanted = []
        for row in local["rows"]:
            if not row["ldraw_id"]:
                ids = [p for p in [*row["ldraw_ids"], row["part_id"], *alternate_numbers(row.get("external_ids"), row["part_id"])]
                       if PART_RE.fullmatch(str(p))]
                wanted += [p for p in dict.fromkeys(ids + [PRINT_SUFFIX_RE.sub("", p) for p in ids]) if p not in wanted]
        if job_id:
            self._update_job(job_id, total=len(wanted), message="Asking the LDraw unofficial parts tracker")
        found, not_found, failed = [], [], []
        for number, part in enumerate(wanted, 1):
            if job_id:
                self._update_job(job_id, current_part=part, completed=number - 1,
                                 progress=round(70 * (number - 1) / max(1, len(wanted))),
                                 message=f"Checking LDraw for {part} ({number} of {len(wanted)})")
            try:
                if fetch_unofficial(part, settings.ldraw_library_path):
                    found.append(part)
                else:
                    not_found.append(part)
            except Exception:
                failed.append(part)
        if found or local_ids:
            fresh = self.make_inventory(set_num, {"name": data["set_name"], "num_parts": data["rebrickable_piece_count"]}, parts)
            fresh["fetched_at"] = data["fetched_at"]
            self._keep_prepared(fresh, data)
            self.persist(fresh)
            result = self.build_library(set_num, job_id)
        else:
            # A negative lookup must not rebuild the library or discard prepared files.
            result = {"metrics": copy.deepcopy(data["metrics"]), "files": self.files(set_num)}
        result["metrics"] = {**result["metrics"], "searched_part_ids": len(wanted), "found_part_ids": len(found),
                             "local_part_ids": len(local_ids), "source_errors": len(failed)}
        left = [r for r in self.snapshot(set_num)["rows"] if not r["is_spare"] and not r["stl_file"]]
        text = (f"Found {len(found)} new model(s) in LDraw's unofficial library: {', '.join(found)}. " if found
                else "" if local_ids else "Nothing new found. ")
        if local_ids:
            text += f"Found {len(local_ids)} model(s) in installed local libraries: {', '.join(local_ids)}. "
        if failed:
            text += f"Could not complete {len(failed)} online lookup(s); check your connection and try again. "
        elif not found and wanted:
            text += f"Checked {len(wanted)} candidate ID(s); LDraw's unofficial library has no matching model. "
        text += (f"Still missing: {sum(r['quantity'] for r in left)} piece(s) "
                 f"({', '.join(sorted({r['part_id'] for r in left}))}). Get the physical part, or add a matching STL using the instructions below."
                 if left else "Every piece of the set now has a shape.")
        latest = self.snapshot(set_num)
        latest["source_search"] = {"checked_at": datetime.now(timezone.utc).isoformat(),
                                   "attempted_ids": wanted, "found_ids": found,
                                   "local_found_ids": local_ids,
                                   "not_found_ids": not_found, "failed_ids": failed,
                                   "message": text}
        self.persist(latest)
        result["source_search"] = latest["source_search"]
        result["message"] = text
        return result

    def build_set_project(self, set_num: str):
        """Every converted piece in one Bambu project, one colour per plate. Raw meshes, not fit-tested."""
        from backend.core.set_exporter import MAX_OBJECTS_PER_PLATE, generate_set_project
        data = self.snapshot(set_num)
        if data is None:
            raise ValueError("Fetch inventory first")
        directory = self.directory(set_num)
        booklets = self.ensure_instructions(set_num)
        if not booklets:
            raise ValueError("No assembly PDFs available. Add the instruction PDFs, then build again.")
        attachments = {f"Assembly Guide/{data['set_num']} building instructions {n}.pdf": path
                       for n, path in enumerate(booklets, 1)}
        attachments["Bill of Materials/inventory.csv"] = directory / "inventory.csv"
        previous_projects = self.project_files(set_num)
        result = generate_set_project(data["rows"], directory, directory / "set-plates.3mf",
                                      f"{data['set_num']} {data['set_name']} - all available pieces by colour",
                                      attachments=attachments, ldd_library=self.ldd_library)
        generated_names = result["files"]
        named_files = [project_filename(data['set_num'], data['set_name'], n, len(generated_names))
                       for n in range(1, len(generated_names) + 1)]
        renamed = dict(zip(generated_names, named_files))
        for old_name, new_name in renamed.items():
            (directory / old_name).replace(directory / new_name)
        result["files"] = named_files
        for plate in result["plates"]:
            plate["file_name"] = renamed[plate["file_name"]]
        regular = [r for r in data["rows"] if not r["is_spare"]]
        absent = [r for r in regular if not r["stl_file"]]
        lines = [f"# {data['set_num']} {data['set_name']}: print plates", "",
                 f"{result['total_pieces']} of {sum(r['quantity'] for r in regular)} pieces on "
                 f"{len(result['plates'])} plates, {result['colours']} colours. One colour per plate: load that "
                 "spool, select the plate in Bambu Studio, slice and print it.", "",
                 f"Maximum {MAX_OBJECTS_PER_PLATE} separate objects per plate to stay within Bambu's skip-object limit. "
                 "Larger groups continue on another plate.", "",
                 *([f"A Bambu Studio project holds at most 36 plates, so this set is split into {len(result['files'])} files: "
                    + ", ".join(result["files"]) + ". Every file includes the assembly PDFs and plate guide.", ""]
                   if len(result["files"]) > 1 else []),
                 f"Profile in the file: {result['printer_profile']}. Choose your own printer and filament, then re-slice.",
                 "Each colour has its own filament entry with the LEGO colour, so pieces show in colour in Bambu Studio. "
                 "A plate uses one colour only: load that spool for the plate.",
                 f"{result['watertight_pieces']} pieces are closed (watertight) solids; {result['total_pieces'] - result['watertight_pieces']} "
                 "are raw LDraw surfaces that could not be repaired exactly (listed below). Nothing is fit-tested: print the calibration plate first.",
                 "(plain) = printed part replaced by its plain shape; the decoration is not reproduced.",
                 "(in colour) = printed part painted with its artwork; it sits on the multi-colour plate, which needs "
                 "every filament listed under it loaded (AMS).",
                 f"Assembly: LEGO's own building instructions are at https://www.lego.com/service/buildinginstructions/{data['set_num'].split('-')[0]}. " +
                 (f"{len(booklets)} instruction PDF(s) are inside the 3MF: open the Project tab in Bambu Studio. They are LEGO's copyright, so keep the file for your own use."
                  if booklets else "No instruction PDF was added, so none is inside the 3MF."), ""]
        for plate in result["plates"]:
            where = f" - file {plate['file']}, plate {plate['file_plate']}" if len(result["files"]) > 1 else ""
            lines += [f"## Plate {plate['plate']}: {plate['name']}" + (f" (#{plate['colour_rgb']})" if plate['colour_rgb'] else "")
                      + f" - {plate['pieces']} pieces{where}", ""]
            if len(plate["filaments"]) > 1:
                lines += ["Filaments: " + ", ".join(f"{f['number']} {f['colour']}" for f in plate["filaments"]), ""]
            lines += [f"- {part['quantity']} x {part['part_id']} {part['name']}"
                      f"{' (in colour)' if part.get('painted') else ' (plain)' if part['plain_shape'] else ''}"
                      for part in plate["parts"]]
            lines.append("")
        if result["turned_parts"]:
            lines += ["## Turned onto another face", "",
                      "Studs-up left almost no first layer, so these lie on their largest flat face. Check them; some need a brim or supports.", ""]
            lines += [f"- {part}" for part in result["turned_parts"]] + [""]
        if result["raw_parts"]:
            lines += ["## Not watertight", "", "These shapes are still raw LDraw surfaces. They normally slice; check them in the preview.", ""]
            lines += [f"- {part}" for part in result["raw_parts"]] + [""]
        other = sorted({f"{r['part_id']} {r['name']}: {SOURCES[r['geometry_source']]}" for r in regular
                        if r["stl_file"] and r.get("geometry_source") not in ("", "official", None)})
        if other:
            lines += ["## From other sources", "", "Not from the official LDraw library; check these shapes before printing.", ""]
            lines += [f"- {part}" for part in other] + [""]
        if result.get("not_painted"):
            lines += ["## Artwork not applied", ""] + [f"- {item}" for item in result["not_painted"]] + [""]
        lines += ["## Not in this file", ""]
        lines += [f"- {r['quantity']} x {r['part_id']} {r['name']} - {r['colour']}: {r['reason']}" for r in absent] or ["- Nothing."]
        atomic_write(directory / "set-plates.md", ("\n".join(lines) + "\n").encode("utf-8"))
        for name in result["files"]:
            with zipfile.ZipFile(directory / name, "a", zipfile.ZIP_DEFLATED) as archive:
                archive.write(directory / "set-plates.md", "Auxiliaries/Others/plate guide.md")
        data["whole_set_3mf_generated"] = True
        data["set_project_files"] = named_files
        atomic_json(directory / "set-project-files.json", {"files": named_files})
        self.persist(data)
        for old_name in previous_projects:
            if old_name not in named_files:
                (directory / old_name).unlink(missing_ok=True)
        return {"metrics": {"total_pieces": result["total_pieces"], "plates": len(result["plates"]),
                            "colours": result["colours"], "unique_geometries": result["unique_geometries"],
                            "instruction_pdfs": len(booklets), "project_files": len(result["files"])},
                "files": self.files(set_num)}

    def build_calibration(self, set_num: str):
        from backend.core.bambu_exporter import generate_calibration
        directory = self.directory(set_num)
        output = directory / "calibration"
        result = generate_calibration(output)
        # Keys match bambu_exporter.generate_calibration; download names stay allowlisted.
        aliases = {"calibration_3mf": "calibration.3mf", "report": "calibration-report.json",
                   "stl_zip": "calibration-stl.zip"}
        result_files = result.get("files", {})
        for key, canonical in aliases.items():
            source = Path(result_files[key]).resolve()
            if not source.is_relative_to(output.resolve()) or not source.is_file():
                raise ValueError("Calibration exporter returned a file outside its output directory")
            atomic_write(directory / canonical, source.read_bytes())
        metrics = {"total_pieces": result.get("total_pieces"), "unique_part_ids": result.get("unique_part_ids")}
        return {"metrics": metrics, "files": self.files(set_num)}


workflow_service = WorkflowService()
