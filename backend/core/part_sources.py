"""Where part geometry can come from, in the order they are tried.

1. official    - the local official LDraw library (no network).
2. unofficial  - LDraw's unofficial parts tracker: parts submitted but not yet certified.
                 Fetched on request only, then kept in <ldraw>/Unofficial like LDraw's own layout.
3. ldd         - a LEGO Digital Designer parts library on this computer (the community "Custom LDD
                 Updates"), read by ldd_source.py. Only for parts LDraw does not have.
4. custom      - an STL the user drops into the set's `custom` folder, named <part id>.stl.

Unofficial files are CC BY 4.0 like the official library; keep the author line in each file.
"""
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

UNOFFICIAL_URL = "https://library.ldraw.org/library/unofficial"
SOURCES = {"official": "LDraw official library", "unofficial": "LDraw unofficial parts tracker",
           "ldd": "Custom LDD parts library (local folder)",
           "custom": "Your own STL (custom folder)"}
NAME_RE = re.compile(r"(?:(?:s|48|8)/)?[a-z0-9_-]{1,80}\.dat\Z")
MAX_FILES, MAX_BYTES, TIMEOUT = 150, 4_000_000, 20


def _download(url: str):
    """Bytes, or None when the file does not exist. Retries only temporary failures."""
    request = urllib.request.Request(url, headers={"User-Agent": "BrickGen-set-to-print"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("Unofficial part file is too large")
            return data
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(1.5 * (2 ** attempt))


def _local(ldraw: Path, folder: str, name: str):
    for root in (ldraw, ldraw / "Unofficial"):
        path = root / folder / name
        if path.is_file():
            return path
    return None


def fetch_unofficial(part_id: str, ldraw: Path, download=_download) -> bool:
    """Fetch a part and every sub-file it needs from the unofficial tracker. True if now usable."""
    ldraw = Path(ldraw)
    name = f"{part_id.strip().lower().removesuffix('.dat')}.dat"
    if not NAME_RE.fullmatch(name) or "/" in name:
        return False
    queue, seen, fetched = [("parts", name)], set(), {}
    while queue:
        folder, name = queue.pop()
        if (folder, name) in seen:
            continue
        seen.add((folder, name))
        if len(seen) > MAX_FILES:
            raise ValueError("Unofficial part needs too many files")
        path = _local(ldraw, folder, name)
        if path:
            # Official files are complete. Unofficial ones may have been cut short by an earlier failure.
            if ldraw / "Unofficial" not in path.parents:
                continue
            data = path.read_bytes()
        else:
            data = download(f"{UNOFFICIAL_URL}/{folder}/{name}")
            if data is None:
                if folder == "parts" and "/" not in name and not fetched and len(seen) == 1:
                    return False          # the part itself is not on the tracker
                if folder == "parts":     # a sub-file reference may be a primitive instead
                    queue.append(("p", name))
                    seen.discard(("p", name))
                    continue
                raise ValueError(f"Unofficial part needs a file that is not available: {name}")
            fetched[(folder, name)] = data
            time.sleep(0.2)               # stay polite to the tracker
        for line in data.decode("utf-8", "replace").splitlines():
            fields = line.split()
            if len(fields) >= 15 and fields[0] == "1":
                reference = " ".join(fields[14:]).lower().replace("\\", "/")
                if not NAME_RE.fullmatch(reference):
                    raise ValueError("Unofficial part has an unexpected file reference")
                if not (_local(ldraw, "parts", reference) or _local(ldraw, "p", reference)
                        or ("parts", reference) in fetched or ("p", reference) in fetched):
                    queue.append(("parts", reference))
    for (folder, name), data in fetched.items():     # write only once the whole part resolved
        target = ldraw / "Unofficial" / folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return _local(ldraw, "parts", f"{part_id.strip().lower().removesuffix('.dat')}.dat") is not None


def source_of(part_file: Path) -> str:
    return "unofficial" if "unofficial" in (p.lower() for p in Path(part_file).parts) else "official"
