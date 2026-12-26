"""The app's own PostgreSQL: started with the app, on this computer only, stopped with it."""
import json
import msvcrt
import os
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CASE_DATA", ROOT / "data"))
_dsn: dict[str, dict] = {}
_pool: ConnectionPool | None = None
_lock = None


class AlreadyOpen(Exception):
    """Another copy of the app is using this data folder."""


def lock(data: Path):
    """Held until this program ends, even if it crashes. Two copies would stop each other's database."""
    f = (data / "app.lock").open("a")
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        raise AlreadyOpen from None
    return f


def _bin(name: str) -> str:
    places = [ROOT / "runtime/pgsql/bin", *sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin"), reverse=True)]
    for p in places:
        if (p / f"{name}.exe").is_file():
            return str(p / f"{name}.exe")
    raise RuntimeError("PostgreSQL was not found on this computer")


def _run(*args: str) -> int:
    # Never capture output: the database keeps the pipe open and the call would hang.
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


def start(data: Path | None = None) -> None:
    global DATA, _pool, _lock
    DATA = Path(data or DATA).resolve()
    cluster, secret = DATA / "pg", DATA / "secret.json"
    DATA.mkdir(parents=True, exist_ok=True)
    _lock = lock(DATA)
    if not (cluster / "PG_VERSION").exists():
        keys = {"owner": secrets.token_urlsafe(32), "app": secrets.token_urlsafe(32)}
        secret.write_text(json.dumps(keys))
        with tempfile.TemporaryDirectory() as t:
            pw = Path(t) / "pw"
            pw.write_text(keys["owner"])
            if _run(_bin("initdb"), "-D", str(cluster), "-U", "owner", f"--pwfile={pw}", "-A", "scram-sha-256", "-E", "UTF8", "--locale=C"):
                raise RuntimeError("the database could not be created")
        with (cluster / "postgresql.conf").open("a") as f:
            # No case data in log files, not even inside error messages.
            f.write("\nlisten_addresses='127.0.0.1'\nlog_min_messages=fatal\nlog_min_error_statement=panic\n"
                    "log_error_verbosity=terse\nlog_statement=none\nlogging_collector=off\n")
    keys = json.loads(secret.read_text())
    if _run(_bin("pg_ctl"), "-D", str(cluster), "status") == 0:          # left running by a crash
        port = int((cluster / "postmaster.pid").read_text().splitlines()[3])
    else:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if _run(_bin("pg_ctl"), "-D", str(cluster), "-l", str(DATA / "database.log"), "-w", "-o", f"-p {port}", "start"):
            raise RuntimeError("the database could not start")
    for role, name in (("owner", "owner"), ("app", "app")):
        _dsn[role] = dict(host="127.0.0.1", port=port, dbname="postgres", user=name, password=keys[role])
    with connect("owner") as c:
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = 'app'").fetchone():
            c.execute(psycopg.sql.SQL("CREATE ROLE app LOGIN PASSWORD {}").format(keys["app"]))
        c.execute((Path(__file__).parent / "db.sql").read_text(encoding="utf-8"))
    _pool = ConnectionPool(kwargs={**_dsn["app"], "row_factory": dict_row}, min_size=2, max_size=10, open=True)      # connecting takes about 0.1 s on Windows


def stop() -> None:
    if _pool:
        _pool.close()
    _run(_bin("pg_ctl"), "-D", str(DATA / "pg"), "-m", "fast", "-w", "stop")
    if _lock:
        _lock.close()


def connect(role: str = "app"):
    """Use as `with connect() as c:`. Commits at the end, or undoes everything on an error."""
    return _pool.connection() if role == "app" else psycopg.connect(**_dsn[role], row_factory=dict_row)


def query(sql: str, *args) -> list[dict]:
    with connect() as c:
        return c.execute(sql, args).fetchall()


def one(sql: str, *args) -> dict | None:
    with connect() as c:
        return c.execute(sql, args).fetchone()


def run(sql: str, *args) -> None:
    with connect() as c:
        c.execute(sql, args)


def setting(key: str) -> int:
    return int(one("SELECT value FROM settings WHERE key = %s", key)["value"])


def audit(username: str, action: str, case_id: int | None = None, files: str = "", model: str = "") -> None:
    run("INSERT INTO audit_log (username, computer, action, case_id, files, model) VALUES (%s, %s, %s, %s, %s, %s)",
        username, socket.gethostname(), action, case_id, files, model)
