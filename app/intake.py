"""Scanning a case folder and importing the files the officer chose."""
import hashlib
import json
import threading
from pathlib import Path

from app import db, ocr
from app.parse import RECORD_TYPES, Unreadable, detect, file_kind, parse

_TABLES = {"CDR": "calls", "IPDR": "ip_sessions", "CAF": "subscribers", "Bank Statement": "transactions"}
_wake = threading.Event()


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def output_folder(case_id: int) -> Path:
    return db.DATA / "output" / str(case_id)


def scan(case_id: int) -> None:
    """Lists files. Hash first, then a look at the headings. Nothing is imported here."""
    folder = Path(db.one("SELECT folder FROM cases WHERE id = %s", case_id)["folder"])
    ours = db.DATA.resolve()
    known = {f["path"]: f for f in db.query("SELECT * FROM source_files WHERE case_id = %s", case_id)}
    hashes = {f["sha256"]: f["name"] for f in known.values()}
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
        if (ours in path.resolve().parents and ours not in folder.resolve().parents) or path.name.startswith("~$"):
            continue            # generated documents and Excel lock files are never evidence
        rel = path.relative_to(folder).as_posix()
        digest, size = "", 0
        try:
            digest, size = sha256(path), path.stat().st_size
            if rel in known:
                if known[rel]["sha256"] != digest:
                    db.run("UPDATE source_files SET changed = true WHERE id = %s", known[rel]["id"])
                continue
            kind, status, reason = file_kind(path)
            record_type = detect(path, kind) if status == "ready" else "Other"
        except Exception:           # one bad file must not hide the rest
            if rel in known:
                continue
            kind, status, reason, record_type = "unsupported", "unsupported", "The file could not be opened", "Other"
        if digest and digest in hashes:
            status, reason = "duplicate", f"Same contents as {hashes[digest]}"
        hashes.setdefault(digest, rel)
        db.run("INSERT INTO source_files (case_id, path, name, size, sha256, kind, record_type, status, reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
               case_id, rel, path.name, size, digest, kind, record_type, status, reason)


def choose(case_id: int, files: list[dict]) -> list[str]:
    """Queues the confirmed files. Each is {id, record_type}."""
    names = []
    for f in files:
        if f["record_type"] not in RECORD_TYPES:
            raise ValueError("record type")
        row = db.one("UPDATE source_files SET record_type = %s, status = 'queued', reason = '' WHERE id = %s AND case_id = %s "
                     "AND status IN ('ready', 'failed', 'imported') RETURNING name", f["record_type"], f["id"], case_id)
        if row:
            names.append(row["name"])
    _wake.set()
    return names


def _fail(f: dict, reason: str) -> None:
    """If an earlier import of this file worked, its records stay in use, and the officer is told."""
    kept = next((t for t, table in _TABLES.items() if db.one(f"SELECT 1 FROM {table} WHERE file_id = %s LIMIT 1", f["id"])), None)
    if kept:
        db.run("UPDATE source_files SET status = 'imported', record_type = %s, reason = %s WHERE id = %s", kept, f"The last import failed: {reason}. The earlier records are still in use.", f["id"])
    else:
        db.run("UPDATE source_files SET status = 'failed', reason = %s WHERE id = %s", reason, f["id"])


def import_file(f: dict) -> None:
    """All or nothing: an interrupted import leaves no half-read file behind."""
    folder = Path(db.one("SELECT folder FROM cases WHERE id = %s", f["case_id"])["folder"])
    path = folder / f["path"]
    try:
        if sha256(path) != f["sha256"]:
            db.run("UPDATE source_files SET changed = true WHERE id = %s", f["id"])
            return _fail(f, "This file has changed since it was first read")
        result = parse(path, f["kind"], f["record_type"], ocr.rows(f) if f["kind"] in ocr.KINDS else None)
    except Unreadable as e:
        return _fail(f, str(e))
    except OSError:
        return _fail(f, "The file could not be opened")
    own = {"case_id": f["case_id"], "file_id": f["id"]}
    with db.connect() as c:
        for table in (*_TABLES.values(), "accounts", "rejected_rows"):
            c.execute(f"DELETE FROM {table} WHERE file_id = %s", (f["id"],))
        for table, rows in ((_TABLES[f["record_type"]], result.rows), ("rejected_rows", result.rejected),
                            ("accounts", result.accounts)):
            if rows:
                cols = [*own, *rows[0]]
                with c.cursor().copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
                    for r in rows:
                        copy.write_row([*own.values(), *(v.replace("\0", "") if isinstance(v, str) else v for v in r.values())])
        c.execute("UPDATE source_files SET status = 'imported', reason = '', rows_read = %s, rows_rejected = %s, warnings = %s WHERE id = %s",
                  (result.read, len(result.rejected), json.dumps(result.warnings), f["id"]))
        c.execute("UPDATE cases SET last_activity = now() WHERE id = %s", (f["case_id"],))


def work_once() -> bool:
    f = db.one("UPDATE source_files SET status = 'importing' WHERE id = (SELECT id FROM source_files WHERE status = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *")
    if not f:
        return False
    try:
        import_file(f)
    except Exception as e:          # one bad file must not stop the rest; record the kind of error, never the contents
        _fail(f, f"Unexpected problem ({type(e).__name__})")
    return True


def wake() -> None:
    _wake.set()


def start_worker() -> None:
    db.run("UPDATE source_files SET status = 'queued' WHERE status = 'importing'")        # resume after a restart

    mine = db._pool

    def loop():
        while db._pool is mine:          # a worker never touches files in another database
            _wake.clear()
            try:
                while work_once():
                    pass
            except Exception:
                pass                # the database is restarting or closing; try again
            _wake.wait(5)
    threading.Thread(target=loop, daemon=True).start()
