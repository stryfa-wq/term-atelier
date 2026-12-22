"""Quick launcher: start the workbench, then show it in a native window.

Run with ``python launcher.py`` (see start.bat / start.sh), or freeze it into a
portable Windows exe::

    pyinstaller --onefile --noconsole --name TermAtelier \
        --collect-all term_atelier --collect-all webview launcher.py

Window mode: if ``pywebview`` is installed (``pip install -e ".[desktop]"``),
the workbench opens in a real desktop window (Edge WebView2 on Windows, no
browser chrome).  Otherwise it falls back to the default browser.  When frozen,
``data\\`` and ``plugins\\`` are resolved next to the exe, so the whole
workbench (data included) is a folder you can carry on a USB stick.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from term_atelier.web import create_app

HOST = os.environ.get("TA_HOST", "127.0.0.1")
PORT = int(os.environ.get("TA_PORT", "8765"))
URL = f"http://{HOST}:{PORT}"
TITLE = "术语工坊 · Term Atelier"


def _wait_ready(timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def _open_window(icon: Path | None) -> bool:
    """Try the native desktop window; True = window ran and has been closed."""
    try:
        import webview
    except Exception:
        return False
    try:
        webview.create_window(
            TITLE, URL,
            width=1440, height=900, min_size=(1024, 680),
            icon=str(icon) if icon else None,
        )
        webview.start()
        return True
    except Exception:
        # No usable GUI backend (headless / missing GTK): fall back to browser.
        return False


def _icon_path(base: Path) -> Path | None:
    # 外部 assets\ 优先；单文件 exe 里 PyInstaller 解包目录 sys._MEIPASS 兜底
    roots = [base / "assets" / "term-atelier.png"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass) / "assets" / "term-atelier.png")
    return next((p for p in roots if p.is_file()), None)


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

    force_browser = os.environ.get("TA_BROWSER") == "1"
    icon = _icon_path(base)

    if not force_browser:
        server = threading.Thread(
            target=uvicorn.run, args=(app,),
            kwargs={"host": HOST, "port": PORT, "log_config": None},
            daemon=True,
        )
        server.start()
        if _wait_ready() and _open_window(icon):
            return  # window closed -> daemon server dies with the process
        print(f"{TITLE}: {URL}  （窗口不可用，已改用浏览器；关闭本窗口即停止服务）")
        webbrowser.open(URL)
        server.join()
        return

    print(f"{TITLE}: {URL}  （关闭本窗口即停止服务）")
    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    # log_config=None: no uvicorn console logging, which keeps pythonw (the
    # no-console shortcut) from tripping over its missing stdout/stderr.
    uvicorn.run(app, host=HOST, port=PORT, log_config=None)


if __name__ == "__main__":
    main()
