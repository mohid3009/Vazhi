"""The desktop window goes to the address the moment it is printed, so the app must already be listening."""
import socket
import subprocess
import sys

from app import db


def test_the_address_works_as_soon_as_it_is_given(tmp_path):
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "app.desktop", "--window", "--data", str(tmp_path / "data")],
                         cwd=db.ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        port = int(p.stdout.readline().rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", port), timeout=0.3) as s:
            s.settimeout(20)
            s.sendall(b"GET /api/state HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            assert s.recv(100).startswith(b"HTTP/1.1 200")
    finally:
        p.stdin.close()             # as when the window closes
        assert p.wait(30) == 0
