"""Starts the app in its own window:  python -m app.desktop

    --browser       no window; prints the address instead (for development)
    --data FOLDER   keep the database and documents somewhere else
"""
import argparse
import ctypes
import socket
import threading
import time
from pathlib import Path

import uvicorn

from app import db


class Bridge:
    """The only thing the page can ask Windows for: the folder picker."""
    _window = None

    def pick_folder(self) -> str | None:
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--browser", action="store_true")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--data", type=Path)
    a = p.parse_args()
    try:
        db.start(a.data)
    except db.AlreadyOpen:
        text = "வழக்கு மேசை ஏற்கனவே திறந்துள்ளது." if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x49 else "Case Desk is already open."      # Windows in Tamil
        print(text) if a.browser else ctypes.windll.user32.MessageBoxW(None, text, "Case Desk", 0x40)
        return
    try:
        from app import main as web
        web.startup()
        with socket.socket() as s:
            s.bind(("127.0.0.1", a.port))
            port = s.getsockname()[1]
        # No access log and no error text: both could contain case data.
        server = uvicorn.Server(uvicorn.Config(web.app, host="127.0.0.1", port=port, access_log=False, log_level="critical"))
        if a.browser:
            print(f"http://127.0.0.1:{port}", flush=True)
            server.run()
        else:
            import webview
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            while not server.started and thread.is_alive():
                time.sleep(0.05)
            webview.settings["ALLOW_DOWNLOADS"] = True
            bridge = Bridge()
            bridge._window = webview.create_window("Case Desk", f"http://127.0.0.1:{port}", js_api=bridge, width=1360, height=860, min_size=(960, 640))
            webview.start(private_mode=True)
            server.should_exit = True
            thread.join(5)
        web.model.stop()
    finally:
        db.stop()


if __name__ == "__main__":
    main()
