"""BrickSetPrint: the Windows program.

Starts the local engine (the FastAPI app in this folder) if it is not already running, shows the app in
its own window, and stops the engine again when the window is closed.
Build: .venv\\Scripts\\pyinstaller --noconfirm --onefile --windowed --name BrickSetPrint --icon set-to-print.ico set_to_print_app.py
The exe must stay in this folder: it uses the .venv, .env, part library and cache next to it.
"""
import ctypes
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import webview

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
HOME = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def healthy() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=2) as response:
            return b"healthy" in response.read()
    except OSError:
        return False


def start_engine():
    python = HOME / ".venv" / "Scripts" / "python.exe"
    if not python.is_file() or not (HOME / "backend" / "static" / "index.html").is_file():
        raise RuntimeError(f"Keep BrickSetPrint.exe in the app folder.\nNot found next to it: .venv or backend\n({HOME})")
    (HOME / "cache").mkdir(exist_ok=True)
    log = open(HOME / "cache" / "server.stderr.log", "ab")
    engine = subprocess.Popen([str(python), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
                              cwd=HOME, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(80):
        if engine.poll() is not None:
            raise RuntimeError("The engine stopped while starting. See cache\\server.stderr.log.")
        if healthy():
            return engine
        time.sleep(0.25)
    engine.terminate()
    raise RuntimeError("The engine did not start in time. See cache\\server.stderr.log.")


def main():
    engine = None
    try:
        if not healthy():
            engine = start_engine()
    except RuntimeError as error:
        ctypes.windll.user32.MessageBoxW(None, str(error), "BrickSetPrint", 0x10)
        return 1
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True                       # the page saves 3MF/CSV/PDF files
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True        # LEGO's instructions page etc.
        webview.create_window("BrickSetPrint", URL, width=1320, height=920, min_size=(900, 600))
        # Keep the sign-in between runs.
        webview.start(private_mode=False, storage_path=str(HOME / "cache" / "window"))
    finally:
        if engine:
            engine.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
