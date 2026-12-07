"""Opt-in printed-part artwork (the community Custom LDD Updates pack).

The pack holds artwork for printed parts (faces, printed tiles) and the second colour of two-colour parts.
That artwork belongs to the LEGO Group, so BrickSetPrint never downloads it by itself: each user turns it on
in the app and agrees to the notice first. Without it, printed parts come out in their plain colour.
"""
import hashlib
import shutil
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from backend.config import settings

PACK_URL = ("https://github.com/stephan3321/LDD-custom-update-releases/releases/download/"
            "20260816_v1.0/20260816_v1.0.zip")
PACK_SHA256 = "461c1cff801bcf4ec0d0f9c934fedf84926024d6f3e445359813b3924f36652b"
CONSENT_FILE = "ACCEPTED.txt"
NOTICE = ("This downloads a third-party pack (Custom LDD Updates, about 200 MB) with artwork owned by the "
          "LEGO Group. Use it for personal prints only. Do not sell or share prints or files made with it. "
          "You are responsible for how you use it.")

_lock = threading.Lock()
_state = {"state": "idle", "message": "", "progress": 0}


def library() -> Path:
    """Same place the workflow reads the LDD library from: next to the LDraw library."""
    return settings.ldraw_library_path.parent / "ldd"


def installed(folder: Path = None) -> bool:
    folder = Path(folder or library())
    return (folder / "Primitives").is_dir() or (folder / "db" / "Primitives").is_dir()


def status() -> dict:
    with _lock:
        current = dict(_state)
    current.update({"installed": installed(), "notice": NOTICE})
    if current["installed"] and current["state"] != "installing":
        current["state"] = "installed"
    return current


def _set(**values):
    with _lock:
        _state.update(values)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _download(target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(PACK_URL, timeout=60) as response, open(partial, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                _set(progress=min(90, int(done * 90 / total)))
    if digest.hexdigest() != PACK_SHA256:
        partial.unlink(missing_ok=True)
        raise RuntimeError("The download did not match the expected file. Try again later.")
    partial.replace(target)


def _install():
    from backend.core import ldd_source
    try:
        archive = settings.ldraw_library_path.parent / "ldd-download" / "20260816_v1.0.zip"
        if not archive.is_file() or _sha256(archive) != PACK_SHA256:
            _set(message="Downloading the printed-artwork pack…")
            _download(archive)
        _set(message="Unpacking…", progress=92)
        # Unpack beside the library and swap it in at the end, so a failed unpack never looks "installed".
        folder, staging = library(), library().with_name("ldd.installing")
        shutil.rmtree(staging, ignore_errors=True)
        counts = ldd_source.install_pack(archive, staging)
        if folder.exists():
            shutil.rmtree(folder)
        staging.replace(folder)
        (folder / CONSENT_FILE).write_text(
            f"Printed-part artwork turned on {datetime.now(timezone.utc).isoformat(timespec='seconds')}.\n"
            f"The user agreed to: {NOTICE}\n", encoding="utf-8")
        _set(state="installed", progress=100,
             message=f"Printed artwork is on: {counts['artwork']} artwork files, {counts['shapes']} extra shapes.")
    except Exception as error:  # report any failure to the page; nothing is half-enabled
        _set(state="failed", progress=0, message=f"Could not turn on printed artwork: {error}")


def start(accepted: bool) -> dict:
    if not accepted:
        raise ValueError("Tick the box to agree to the notice first.")
    with _lock:
        if _state["state"] == "installing":
            return dict(_state)
        _state.update(state="installing", message="Starting…", progress=0)
    threading.Thread(target=_install, name="printed-artwork", daemon=True).start()
    return status()
