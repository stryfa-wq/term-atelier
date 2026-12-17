"""Quick launcher: start the web workbench and open the browser.

Run with ``python launcher.py`` (see start.bat / start.sh), or freeze it into a
portable Windows exe::

    pyinstaller --onefile --name TermAtelier --collect-all term_atelier launcher.py

When frozen, ``data\\`` and ``plugins\\`` are resolved next to the exe, so the
whole workbench (data included) is a folder you can carry on a USB stick.
"""

from __future__ import annotations

import os
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from term_atelier.web import create_app

HOST = os.environ.get("TA_HOST", "127.0.0.1")
PORT = int(os.environ.get("TA_PORT", "8765"))
URL = f"http://{HOST}:{PORT}"


def main() -> None:
    if getattr(sys, "frozen", False):
        # PyInstaller exe: keep everything portable next to the executable.
        base = Path(sys.executable).resolve().parent
        os.environ.setdefault("TERM_ATELIER_DATA", str(base / "data"))
        data_dir: Path | None = base / "data"
    else:
        base = Path(__file__).resolve().parent
        data_dir = None
    plugins = base / "plugins"
    app = create_app(data_dir, plugins if plugins.is_dir() else None)
    print(f"Term Atelier 术语工坊: {URL}  （关闭本窗口即停止服务）")
    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    # log_config=None: no uvicorn console logging, which keeps pythonw (the
    # no-console shortcut) from tripping over its missing stdout/stderr.
    uvicorn.run(app, host=HOST, port=PORT, log_config=None)


if __name__ == "__main__":
    main()
