"""Starts the app and prints its address:  python -m app.desktop

    --port N        use this port
    --data FOLDER   keep the database and documents somewhere else
    --demo          made-up cases and no passwords, in a folder of its own
    --window        started by the desktop window (desktop/): stop when it closes our input
"""
import argparse
import ctypes
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from app import db, demo


def say(tamil: str, english: str) -> None:
    """The window shows this line to the officer, in the language Windows uses."""
    print(tamil if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x49 else english, flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--window", action="store_true")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--data", type=Path)
    a = p.parse_args()
    try:
        db.start(a.data or (demo.FOLDER if a.demo else None))
    except db.AlreadyOpen:
        return say("வழி செயலி ஏற்கனவே திறந்துள்ளது.", "Vazhi is already open.")
    try:
        if a.demo:
            demo.prepare()
        from app import main as web
        web.startup()
        # Listening before the address is given out: the window goes there at once, and would show "can't reach this page".
        listening = socket.create_server(("127.0.0.1", a.port))
        # No access log and no error text: both could contain case data.
        server = uvicorn.Server(uvicorn.Config(web.app, access_log=False, log_level="critical", timeout_graceful_shutdown=3))
        if a.window:
            def wait_for_close():
                sys.stdin.buffer.read()
                server.should_exit = True
            threading.Thread(target=wait_for_close, daemon=True).start()
        print(f"http://127.0.0.1:{listening.getsockname()[1]}", flush=True)
        server.run(sockets=[listening])
        web.model.stop()
    except demo.RealData:
        say("இந்தத் தரவுக் கோப்புறையில் உண்மையான கணக்குகள் உள்ளன. மாதிரிப் பயன்முறையில் திறக்க முடியாது.", "This data folder has real accounts, so it cannot be opened as a demo.")
    finally:
        db.stop()


if __name__ == "__main__":
    main()
