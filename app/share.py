"""A whole case in one password-locked file, to move it to Vazhi on another computer.

Layout: MAGIC, salt, nonce, then AES-256-GCM over a zip of case.json, evidence/ and documents/.
The key comes from the password with scrypt. A changed byte or wrong password opens nothing.
"""
import hashlib
import io
import json
import os
import shutil
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg import sql

from app import db, intake

MAGIC = b"CASEDESK1\n"          # the app's first name; changing it would lock out files already shared
LIMIT = 1_500_000_000       # ponytail: built in memory; stream it if a case ever gets near this
# source_files first, because the rest point at its rows
TABLES = ("source_files", "ocr_pages", "calls", "accounts", "transactions", "ip_sessions", "subscribers", "rejected_rows", "messages", "turns", "documents")
CASE = ("crime_no", "incident_date", "station", "district", "description", "status")


class BadPackage(Exception):
    """Wrong password, a damaged file, or not one of ours. Which of these is not said."""


class TooLarge(Exception):
    pass


def _key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=2**28, dklen=32)


def seal(data: bytes, password: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, data, MAGIC)


def _open(blob: bytes, password: str) -> bytes:
    start = len(MAGIC)
    if not blob.startswith(MAGIC) or len(blob) < start + 44:
        raise BadPackage
    salt, nonce = blob[start:start + 16], blob[start + 16:start + 28]
    return AESGCM(_key(password, salt)).decrypt(nonce, blob[start + 28:], MAGIC)


def _inside(path: str) -> str:
    """A path from a package is used to write and later read files, so it may only go downwards."""
    if not isinstance(path, str) or any(x in ("", ".", "..") or "\\" in x or ":" in x or "\0" in x for x in path.split("/")):
        raise BadPackage
    return path


def pack(case_id: int, user_id: int, password: str) -> bytes:
    case = db.one("SELECT * FROM cases WHERE id = %s AND owner = %s", case_id, user_id)
    tables = {t: db.query(f"SELECT * FROM {t} WHERE case_id = %s ORDER BY id", case_id) for t in TABLES}
    files = {}
    if case["folder"]:
        folder = Path(case["folder"])
        if tables["source_files"] and not folder.is_dir():
            raise FileNotFoundError(folder)
        files = {f"evidence/{f['path']}": folder / f["path"] for f in tables["source_files"]}
    for d in tables["documents"]:
        path = Path(d["path"])
        d["path"] = path.name
        files[f"documents/{path.name}"] = path
    files = {name: path for name, path in files.items() if path.is_file()}       # a deleted file leaves its records
    if sum(p.stat().st_size for p in files.values()) > LIMIT:
        raise TooLarge
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("case.json", json.dumps({"case": {k: case[k] for k in CASE}, "tables": tables}, default=str, ensure_ascii=False))
        for name, path in files.items():
            z.write(path, name)
    return seal(out.getvalue(), password)


def unpack(blob: bytes, password: str, user_id: int) -> int:
    """Adds the case as a new one owned by this officer. All of it, or nothing."""
    made: list[Path] = []
    try:
        with zipfile.ZipFile(io.BytesIO(_open(blob, password))) as z:
            if sum(i.file_size for i in z.infolist()) > LIMIT * 2:
                raise BadPackage
            data = json.loads(z.read("case.json"))
            return _restore(z, data["case"], data["tables"], user_id, made)
    except Exception as e:          # whatever is wrong inside, the answer is the same and nothing stays
        for folder in made:
            shutil.rmtree(folder, ignore_errors=True)
        raise BadPackage from e


def _restore(z: zipfile.ZipFile, case: dict, tables: dict, user_id: int, made: list[Path]) -> int:
    with db.connect() as c:         # one transaction: an error undoes every row
        case_id = c.execute(sql.SQL("INSERT INTO cases (owner, {}) VALUES (%s, {}) RETURNING id").format(
            sql.SQL(", ").join(map(sql.Identifier, CASE)), sql.SQL(", ").join(sql.Placeholder() * len(CASE))),
            [user_id, *(case[k] for k in CASE)]).fetchone()["id"]
        evidence, output = db.DATA / "imported" / str(case_id), intake.output_folder(case_id)
        for folder in (evidence, output):
            shutil.rmtree(folder, ignore_errors=True)       # left by an earlier database
            made.append(folder)
        evidence.mkdir(parents=True)
        c.execute("UPDATE cases SET folder = %s WHERE id = %s", (str(evidence), case_id))
        file_ids: dict[int, int] = {}
        for table in TABLES:
            # Only columns this database has are taken from the file, never a name it made up.
            known = {r["column_name"]: r["data_type"] for r in c.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = %s AND table_schema = 'public' ORDER BY ordinal_position", (table,))
                     if r["column_name"] != "id"}
            for row in tables.get(table, []):
                old = row.get("id")
                row = {k: row.get(k) for k in known} | {"case_id": case_id}
                if "user_id" in known:
                    row["user_id"] = user_id
                if "file_id" in known:
                    row["file_id"] = file_ids[row["file_id"]]
                if table == "source_files":
                    _inside(row["path"])
                    if row["status"] in ("queued", "importing"):
                        row["status"] = "ready"
                    if row["status"] in ("to read", "reading"):
                        row["status"], row["reason"] = "needs OCR", ""
                if table == "messages":
                    row["sources"] = [s | {"case_id": case_id} for s in row["sources"] or []]
                if table == "documents":
                    row["author"] = user_id
                    row["path"] = str(output / _inside(row["path"]).replace("/", "_"))
                for k, kind in known.items():       # by type, not name: calls.other is a phone number, messages.other is not
                    if kind == "jsonb" and row[k] is not None:
                        row[k] = json.dumps(row[k], ensure_ascii=False)
                new = c.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
                    sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, row)), sql.SQL(", ").join(sql.Placeholder() * len(row))),
                    list(row.values())).fetchone()["id"]
                if table == "source_files":
                    file_ids[old] = new
        for name in z.namelist():
            kind, _, rest = name.partition("/")
            if kind in ("evidence", "documents") and rest:
                target = (evidence if kind == "evidence" else output) / _inside(rest)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(name))
    return case_id
