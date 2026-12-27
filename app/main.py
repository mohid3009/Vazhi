"""Routes, login and role checks. Every case route checks that the case is the officer's own."""
import csv
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
from dataclasses import asdict
from datetime import date
from io import StringIO
from pathlib import Path
from typing import Literal

import bcrypt
import psycopg
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import analysis, anonymise, db, demo, docask, docs, graph, intake, ocr, share
from app.ai import chat, memory
from app.ai.answer import Answer, message
from app.ai.route import RECENT_TURNS, Route, Turn, warm
from app.ai.server import ModelServer, ModelUnavailable, NotHeard
from app.ai.tools import REGISTRY, Item
from app.trail import Book, trail

MODELS = db.ROOT / "models"
MAX_TRIES, WAIT_SECONDS = 5, 60
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
model = ModelServer(MODELS / "manifest.json")
_sessions: dict[str, dict] = {}         # kept in memory, so closing the app signs everyone out
_tries: dict[str, list[float]] = {}


def startup() -> None:
    """Called after the database is up."""
    analysis.connect()
    docs.add_sample_templates()
    intake.start_worker()
    ocr.start_worker()
    chosen = db.one("SELECT value FROM settings WHERE key = 'model'")
    if chosen:
        use_model(MODELS / chosen["value"])


def use_model(manifest: Path) -> None:
    global model
    model.stop()
    model = ModelServer(manifest)


# ---------- protection ----------

@app.middleware("http")
async def guard(request: Request, call_next):
    host = request.headers.get("host", "").rsplit(":", 1)[0]
    if host not in ("127.0.0.1", "localhost") or request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return JSONResponse({"error": "refused"}, 403)          # a web page elsewhere is trying to reach the app
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(Exception)
async def failed(_request: Request, e: Exception):
    return JSONResponse({"error": "unexpected", "code": type(e).__name__}, 500)        # never the message: it can hold case data


def refuse(code: int, name: str, **more):
    raise HTTPException(code, {"error": name, **more})


@app.exception_handler(HTTPException)
async def refused(_request: Request, e: HTTPException):
    return JSONResponse(e.detail if isinstance(e.detail, dict) else {"error": str(e.detail)}, e.status_code)


def _cookie() -> str:
    return "demo" if demo.on else "session"         # browsers ignore the port, so the two windows would overwrite each other's


def current(request: Request) -> dict:
    s = _sessions.get(request.cookies.get(_cookie(), ""))
    if not s:
        refuse(401, "login")
    if time.monotonic() - s["seen"] > db.setting("lock_minutes") * 60:
        del _sessions[request.cookies[_cookie()]]
        refuse(401, "locked")
    user = db.one("SELECT id, username, full_name, role, must_change, toured FROM users WHERE id = %s AND active", s["user"])
    if not user:
        refuse(401, "login")
    if user["must_change"] and request.url.path not in ("/api/state", "/api/password", "/api/logout"):
        refuse(403, "change_password")          # an administrator knows this password, so it opens nothing
    if request.headers.get("x-background") != "1":          # progress checks do not count as activity
        s["seen"] = time.monotonic()
    return user


def io(user: dict = Depends(current)) -> dict:
    if user["role"] != "IO":
        refuse(403, "io_only")
    return user


def admin(user: dict = Depends(current)) -> dict:
    if user["role"] != "ADMIN":
        refuse(403, "admin_only")
    return user


def own_case(case_id: int, user: dict = Depends(io)) -> dict:
    case = db.one("SELECT * FROM cases WHERE id = %s AND owner = %s", case_id, user["id"])
    if not case:
        refuse(403, "not_your_case")
    return {**case, "user": user}


def log(case: dict, action: str, files: str = "", model_info: str = "") -> None:
    db.audit(case["user"]["username"], action, case["id"], files, model_info)


# ---------- login ----------

class NewUser(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_.\-]{3,40}$")
    password: str = Field(min_length=10, max_length=72)
    full_name: str = Field("", max_length=80)
    role: Literal["IO", "ADMIN"] = "IO"


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


def _hash(password: str) -> str:
    if len(password.encode()) > 72:         # bcrypt reads no further than this
        refuse(422, "password_long")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


def _add_user(u: NewUser, role: str, must_change: bool = False) -> None:
    try:
        db.run("INSERT INTO users (username, full_name, role, password_hash, must_change) VALUES (%s, %s, %s, %s, %s)", u.username.lower(), u.full_name, role, _hash(u.password), must_change)
    except psycopg.errors.UniqueViolation:
        refuse(409, "username_taken")


class Look(BaseModel):
    lang: Literal["en", "ta"]
    theme: Literal["light", "dark"]


def _look() -> dict:
    kept = {r["key"]: r["value"] for r in db.query("SELECT key, value FROM settings WHERE key IN ('lang', 'theme')")}
    return {"lang": "en", "theme": "light"} | kept


# Kept here because the window is private: it forgets everything when it closes. Open to all, as the sign-in page has the language button.
@app.post("/api/look")
def set_look(look: Look):
    for k, v in look.model_dump().items():
        db.run("INSERT INTO settings VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", k, v)
    return {}


@app.get("/api/state")
def state(request: Request):
    try:
        user = current(request)
    except HTTPException:
        user = None
    return {"setup": not db.one("SELECT 1 FROM users LIMIT 1"), "user": user, "lock_minutes": db.setting("lock_minutes"), "model_ready": model.ready(), "speech": model.hears, "look": _look(), "demo": demo.on and [{"role": role, "username": name, "password": password} for role, (name, _, password) in demo.USERS.items()]}


@app.post("/api/setup")
def setup(u: NewUser):
    if db.one("SELECT 1 FROM users LIMIT 1"):
        refuse(403, "already_set_up")
    _add_user(u, "ADMIN")
    db.audit(u.username.lower(), "setup")
    return {}


_NOBODY = bcrypt.hashpw(b"-", bcrypt.gensalt(12))


@app.post("/api/login")
def login(who: Login, response: Response):
    name = who.username.strip().lower()
    recent = [t for t in _tries.get(name, []) if time.monotonic() - t < WAIT_SECONDS]
    if len(recent) >= MAX_TRIES:
        refuse(429, "wait")
    user = db.one("SELECT * FROM users WHERE username = %s AND active", name)
    # Check something even for unknown names, so the time taken does not reveal who exists.
    if not bcrypt.checkpw(who.password.encode()[:72], user["password_hash"].encode() if user else _NOBODY) or not user:
        _tries[name] = [*recent, time.monotonic()]
        db.audit(name, "login failed")
        refuse(401, "wrong_login")
    _tries.pop(name, None)
    return _enter(user, response)


def _enter(user: dict, response: Response) -> dict:
    token = secrets.token_urlsafe(32)
    _sessions[token] = {"user": user["id"], "seen": time.monotonic()}
    response.set_cookie(_cookie(), token, httponly=True, samesite="strict")
    db.audit(user["username"], "login")
    if user["role"] == "IO":
        threading.Thread(target=_warm, daemon=True).start()
    return {}


def _warm() -> None:
    try:
        warm(model)
    except ModelUnavailable:
        pass


@app.post("/api/logout")
def logout(request: Request, user: dict = Depends(current)):
    _sessions.pop(request.cookies.get(_cookie(), ""), None)
    db.audit(user["username"], "logout")
    return {}


class NewPassword(BaseModel):
    old: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=72)


@app.post("/api/password")
def own_password(p: NewPassword, user: dict = Depends(current)):
    row = db.one("SELECT password_hash FROM users WHERE id = %s", user["id"])
    if not bcrypt.checkpw(p.old.encode()[:72], row["password_hash"].encode()):
        refuse(422, "wrong_password")
    if p.old == p.password:
        refuse(422, "same_password")
    db.run("UPDATE users SET password_hash = %s, must_change = false WHERE id = %s", _hash(p.password), user["id"])
    db.audit(user["username"], "changed own password")
    return {}


@app.post("/api/toured")
def toured(user: dict = Depends(current)):
    db.run("UPDATE users SET toured = true WHERE id = %s", user["id"])
    return {}


# ---------- administrator ----------

@app.get("/api/users")
def users(_: dict = Depends(admin)):
    return db.query("SELECT id, username, full_name, role, active, created_at FROM users ORDER BY username")


@app.post("/api/users")
def add_user(u: NewUser, me: dict = Depends(admin)):
    _add_user(u, u.role, True)
    db.audit(me["username"], f"added user {u.username.lower()}")
    return {}


class UserChange(BaseModel):
    active: bool | None = None
    password: str | None = Field(None, min_length=10, max_length=72)


@app.patch("/api/users/{user_id}")
def change_user(user_id: int, c: UserChange, me: dict = Depends(admin)):
    if c.active is False and user_id == me["id"]:
        refuse(409, "yourself")
    row = db.one("UPDATE users SET active = coalesce(%s, active), password_hash = coalesce(%s, password_hash), must_change = must_change OR %s WHERE id = %s RETURNING username",
                 c.active, _hash(c.password) if c.password else None, bool(c.password) and user_id != me["id"], user_id)
    if not row:
        refuse(404, "not_found")
    for token in [t for t, s in _sessions.items() if s["user"] == user_id and user_id != me["id"]]:
        _sessions.pop(token, None)
    for done, action in ((c.password, "reset password of"), (c.active is True, "turned on"), (c.active is False, "turned off")):
        if done:
            db.audit(me["username"], f"{action} {row['username']}")
    return {}


_SETTINGS = {"lock_minutes": (1, 240), "match_minutes": (1, 1440), "call_payment_minutes": (1, 1440), "follow_hours": (1, 720), "rapid_percent": (1, 100), "rapid_minutes": (1, 1440),
             "round_minimum": (1000, 10_000_000), "ocr_percent": (50, 100)}


@app.get("/api/settings")
def settings(_: dict = Depends(admin)):
    return {k: db.setting(k) for k in _SETTINGS}


@app.put("/api/settings")
def save_settings(new: dict[str, int], me: dict = Depends(admin)):
    for k, v in new.items():
        if k not in _SETTINGS or not _SETTINGS[k][0] <= v <= _SETTINGS[k][1]:
            refuse(422, "setting", setting=k)
    for k, v in new.items():
        db.run("UPDATE settings SET value = %s WHERE key = %s", str(v), k)
    db.audit(me["username"], "changed settings: " + ", ".join(f"{k}={v}" for k, v in new.items()))
    return {}


@app.get("/api/audit")
def audit_log(before: int = 2**62, _: dict = Depends(admin)):
    return db.query("SELECT a.*, c.crime_no FROM audit_log a LEFT JOIN cases c ON c.id = a.case_id WHERE a.id < %s ORDER BY a.id DESC LIMIT 200", before)


@app.get("/api/audit.csv")
def export_audit(me: dict = Depends(admin)):
    db.audit(me["username"], "exported audit log")
    out = StringIO()
    w = csv.writer(out)
    w.writerow(["Number", "Time", "User", "Computer", "Action", "Case", "Files", "Model"])
    for r in db.query("SELECT a.*, c.crime_no FROM audit_log a LEFT JOIN cases c ON c.id = a.case_id ORDER BY a.id"):
        # A leading quote stops Excel from running a cell as a formula.
        w.writerow([("'" + x if (x := str(v if v is not None else "")).startswith(("=", "+", "-", "@", "\t")) else x)
                    for v in (r["id"], r["at"], r["username"], r["computer"], r["action"], r["crime_no"], r["files"], r["model"])])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'})


@app.get("/api/anonymous-export")
def anonymous_export(me: dict = Depends(admin)):
    """Data for improving the assistant, with nothing that identifies anyone. Nothing is sent: the administrator saves the file.
    Only words on our own synthetic question list are kept, so an unknown name cannot slip through."""
    listed = (db.ROOT / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    split = lambda text: re.findall(r"[^\W\d_][\w\u0b80-\u0bff]*", text)
    allowed = {w.lower() for line in listed if line.strip() for w in split(json.loads(line)["question"]) if not w[0].isupper() or w.lower() in _COMMON}
    lines = []
    for t in db.query("SELECT turn FROM turns ORDER BY id"):
        words = re.findall(r"[PAINMDH]\d{1,2}\b|[^\W\d_][\w\u0b80-\u0bff]*|\d+", t["turn"]["question_tagged"])
        safe = " ".join(w if re.fullmatch(r"[PAINMDH]\d{1,2}", w) or w.lower() in allowed else "[removed]" for w in words)
        r = t["turn"]["route"]
        lines.append({"question": safe, "tool": r["tool"], "subject": r["subject"], "other": r["other"], "period": r["period"]})
    counts = db.query("SELECT record_type, status, count(*) AS files, sum(rows_read) AS rows, sum(rows_rejected) AS rejected FROM source_files GROUP BY 1, 2 ORDER BY 1, 2")
    db.audit(me["username"], "exported anonymised data")
    note = "Anonymised. Names and numbers are replaced by labels, dates are moved, amounts are rounded. Places, free text and file names are removed."
    body = json.dumps({"note": note, "questions": lines, "imports": counts, "cases": anonymise.cases()}, ensure_ascii=False, indent=1, default=int)
    return Response(body, media_type="application/json", headers={"Content-Disposition": 'attachment; filename="anonymised.json"'})


_COMMON = {"who", "what", "when", "where", "which", "how", "show", "list", "is", "are", "did", "does", "do", "give", "find", "write", "the", "any", "follow", "draft", "generate"}


def _models() -> list[dict]:
    out = []
    for p in [*MODELS.glob("*.json"), *MODELS.glob("*/manifest.json")]:
        m = json.loads(p.read_text(encoding="utf-8"))
        out.append({"id": p.relative_to(MODELS).as_posix(), "name": m["name"], "version": m["version"], "base_model": m.get("base_model"), "licence": m.get("licence"), "sha256": m["sha256"],
                    "installed": (p.parent / m["file"]).is_file(), "in_use": p == model._path})
    return out


@app.get("/api/models")
def models(_: dict = Depends(admin)):
    return _models()


class Choice(BaseModel):
    id: str


@app.put("/api/models")
def choose_model(c: Choice, me: dict = Depends(admin)):
    if c.id not in [m["id"] for m in _models() if m["installed"]]:
        refuse(404, "not_found")
    db.run("INSERT INTO settings VALUES ('model', %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", c.id)
    use_model(MODELS / c.id)
    db.audit(me["username"], "changed model", model=_model_name())
    return {}


class Folder(BaseModel):
    path: str = Field(max_length=1000)


@app.post("/api/models")
def install_model(f: Folder, me: dict = Depends(admin)):
    """Copies a model from a folder, such as a USB drive. The old one is kept. Programs in the folder are never run."""
    source = Path(f.path)
    try:
        m = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        name = m["file"]
        assert re.fullmatch(r"[\w.\-]+\.gguf", name) and all(re.fullmatch(r"[\w.\-]{1,60}", m[k]) and m[k].strip(".") for k in ("name", "version"))
        assert re.fullmatch(r"[0-9a-f]{64}", m["sha256"]) and m["base_model"] and m["licence"] and (source / name).is_file()
    except (OSError, ValueError, KeyError, TypeError, AssertionError):
        refuse(422, "model_package")
    target = MODELS / f"{m['name']}-{m['version']}"
    if target.exists():
        refuse(409, "model_exists")
    part = MODELS / f".new-{secrets.token_hex(4)}"
    part.mkdir()
    try:
        shutil.copyfile(source / name, part / name)
        if intake.sha256(part / name) != m["sha256"]:
            refuse(422, "model_hash")
        keep = {k: m[k] for k in ("name", "version", "base_model", "licence", "file", "sha256")} | {"source": m.get("source", ""), "runtime": "../../runtime/llama-server.exe"}
        (part / "manifest.json").write_text(json.dumps(keep, indent=2), encoding="utf-8")
        os.replace(part, target)
    finally:
        shutil.rmtree(part, ignore_errors=True)
    db.audit(me["username"], f"installed model {m['name']} {m['version']}", files=name, model=m["sha256"])
    return {"id": f"{target.name}/manifest.json"}


# ---------- cases ----------

class NewCase(BaseModel):
    crime_no: str = Field(min_length=1, max_length=60)
    incident_date: date
    station: str = Field(min_length=1, max_length=100)
    district: str = Field(min_length=1, max_length=100)
    description: str = Field("", max_length=4000)


@app.get("/api/cases")
def cases(user: dict = Depends(io)):
    return db.query("SELECT id, crime_no, incident_date, station, district, description, status, folder, last_activity,"
                    " (SELECT count(*) FROM source_files f WHERE f.case_id = cases.id AND f.status = 'imported') AS files"
                    " FROM cases WHERE owner = %s ORDER BY last_activity DESC", user["id"])


@app.post("/api/cases")
def add_case(c: NewCase, user: dict = Depends(io)):
    row = db.one("INSERT INTO cases (owner, crime_no, incident_date, station, district, description) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                 user["id"], c.crime_no, c.incident_date, c.station, c.district, c.description)
    db.audit(user["username"], "created case", row["id"])
    return row


@app.get("/api/cases/{case_id}")
def open_case(case: dict = Depends(own_case)):
    log(case, "opened case")
    return {k: v for k, v in case.items() if k != "user"}


class Status(BaseModel):
    status: Literal["open", "closed"]


@app.patch("/api/cases/{case_id}")
def set_status(s: Status, case: dict = Depends(own_case)):
    db.run("UPDATE cases SET status = %s, last_activity = now() WHERE id = %s", s.status, case["id"])
    log(case, f"marked case {s.status}")
    return {}


@app.post("/api/cases/{case_id}/folder")
def set_folder(f: Folder, case: dict = Depends(own_case)):
    if case["folder"]:
        refuse(409, "folder_set")
    p = Path(f.path)
    if not p.is_absolute() or not p.is_dir():
        refuse(422, "folder")
    if db.DATA.resolve() in [p.resolve(), *p.resolve().parents]:
        refuse(422, "folder")
    db.run("UPDATE cases SET folder = %s WHERE id = %s", str(p), case["id"])
    log(case, "assigned folder", str(p))
    return _scan(case)


def _scan(case: dict):
    intake.scan(case["id"])
    db.run("UPDATE cases SET last_activity = now() WHERE id = %s", case["id"])
    rows = files(case)
    log(case, "scanned folder", ", ".join(f["path"] for f in rows))
    return rows


@app.post("/api/cases/{case_id}/scan")
def scan(case: dict = Depends(own_case)):
    if not case["folder"] or not Path(case["folder"]).is_dir():
        refuse(422, "folder")
    return _scan(case)


@app.get("/api/cases/{case_id}/files")
def files(case: dict = Depends(own_case)):
    return db.query("SELECT id, path, name, size, sha256, read_at, kind, record_type, status, reason, changed, rows_read, rows_rejected, warnings, ocr FROM source_files WHERE case_id = %s ORDER BY path", case["id"])


class Chosen(BaseModel):
    id: int
    record_type: Literal["CDR", "IPDR", "CAF", "Bank Statement"]


@app.post("/api/cases/{case_id}/import")
def import_files(chosen: list[Chosen], case: dict = Depends(own_case)):
    names = intake.choose(case["id"], [c.model_dump() for c in chosen])
    log(case, "imported files", ", ".join(names))
    return {"queued": len(names)}


@app.post("/api/cases/{case_id}/files/{file_id}/ocr")
def read_paper(file_id: int, case: dict = Depends(own_case)):
    log(case, "read scanned paper", ocr.ask(case["id"], file_id) or refuse(404, "not_found"))
    return {}


def _paper(file_id: int, case: dict) -> dict:
    return db.one("SELECT * FROM source_files WHERE case_id = %s AND id = %s AND status IN ('check', 'ready', 'imported', 'failed') AND ocr IS NOT NULL", case["id"], file_id) or refuse(404, "not_found")


@app.get("/api/cases/{case_id}/files/{file_id}/ocr")
def paper(file_id: int, page: int | None = None, case: dict = Depends(own_case)):
    """What was read from one page: by default the first one the officer still has to check."""
    f, limit = _paper(file_id, case), db.setting("ocr_percent")
    pages = db.query("SELECT page, confidence, checked, rows FROM ocr_pages WHERE file_id = %s ORDER BY page", file_id)
    waits = [p["page"] for p in pages if not p["checked"] and (not p["rows"] or any(ocr.low(c, limit) for r in p["rows"] for c in r))]
    p = next((p for p in pages if p["page"] == (page or (waits or [1])[0])), None) or refuse(404, "not_found")
    log(case, "viewed scanned text", f["path"])
    return {"path": f["path"], "status": f["status"], "pages": len(pages), "waits": waits, "page": p["page"], "confidence": p["confidence"], "checked": p["checked"],
            "rows": [[c | {"low": ocr.low(c, limit)} for c in r] for r in p["rows"]]}


class Change(BaseModel):
    row: int
    cell: int
    text: str = Field(max_length=500)


@app.put("/api/cases/{case_id}/files/{file_id}/ocr/{page}")
def check_paper(file_id: int, page: int, changes: list[Change], case: dict = Depends(own_case)):
    f = _paper(file_id, case)
    status = ocr.correct(f, page, [c.model_dump() for c in changes]) or refuse(404, "not_found")
    log(case, f"checked scanned text, page {page}, {len(changes)} corrections", f["path"])
    return {"status": status}


@app.get("/api/cases/{case_id}/files/{file_id}/ocr/{page}/image")
def paper_image(file_id: int, page: int, case: dict = Depends(own_case)):
    f = _paper(file_id, case)
    picture = graph.paper(case["id"], f | {"file": f["path"]}, page) or refuse(404, "not_found")
    return Response(picture, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/cases/{case_id}/files/{file_id}/rejected")
def rejected(file_id: int, offset: int = 0, case: dict = Depends(own_case)):
    f = db.one("SELECT path FROM source_files WHERE case_id = %s AND id = %s", case["id"], file_id)
    if not f:
        refuse(404, "not_found")
    log(case, "viewed rejected rows", f["path"])
    return db.query("SELECT row_no, page, raw, reason FROM rejected_rows WHERE case_id = %s AND file_id = %s ORDER BY id LIMIT 200 OFFSET %s", case["id"], file_id, max(offset, 0))


# ---------- chat ----------

def _turn(t: dict) -> Turn:
    return Turn(t["question_tagged"], Route(**t["route"]), Item(**t["subject"]) if t["subject"] else None)


def _marked(case_id: int, sources) -> list[dict]:
    """The sources, with how sure the reading was for rows that come from a scanned paper."""
    papers = {r["path"]: r["ocr"] for r in db.query("SELECT path, ocr FROM source_files WHERE case_id = %s AND ocr IS NOT NULL", case_id)}
    return [asdict(s) | ({"ocr": papers[s.file]} if s.file in papers and s.case_id == case_id else {}) for s in sources]


class Store:
    """Chat history, always for one case and one officer."""

    def known_names(self, case_id):
        return [r["n"] for r in db.query("SELECT DISTINCT name AS n FROM subscribers WHERE case_id = %s UNION SELECT DISTINCT holder FROM accounts WHERE case_id = %s AND holder IS NOT NULL "
                                         "UNION SELECT DISTINCT party FROM transactions WHERE case_id = %s AND party IS NOT NULL", case_id, case_id, case_id)]

    def turns(self, case_id, user_id):
        rows = db.query("SELECT turn FROM turns WHERE case_id = %s AND user_id = %s ORDER BY id DESC LIMIT 50", case_id, user_id)
        return [_turn(r["turn"]) for r in reversed(rows)]

    def memory(self, case_id, user_id):
        """The stored summary of everything before the last few questions, brought up to date first."""
        kept = db.one("SELECT upto, summary FROM chat_summaries WHERE case_id = %s AND user_id = %s", case_id, user_id) or {"upto": 0, "summary": None}
        older = db.query("SELECT id, turn FROM turns WHERE case_id = %s AND user_id = %s AND id > %s ORDER BY id", case_id, user_id, kept["upto"])[:-RECENT_TURNS]
        if not older:
            return kept["summary"]
        summary = memory.fold(kept["summary"], [_turn(r["turn"]) for r in older])
        db.run("INSERT INTO chat_summaries VALUES (%s, %s, %s, %s) ON CONFLICT (case_id, user_id) DO UPDATE SET upto = excluded.upto, summary = excluded.summary",
               case_id, user_id, older[-1]["id"], json.dumps(summary, ensure_ascii=False))
        return summary

    def save_turn(self, case_id, user_id, turn):
        db.run("INSERT INTO turns (case_id, user_id, turn) VALUES (%s, %s, %s)", case_id, user_id, json.dumps(asdict(turn), ensure_ascii=False))

    def save_message(self, case_id, user_id, role, text, tool=None, answer=None):
        db.run("INSERT INTO messages (case_id, user_id, role, text, label, tool, sources, other) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", case_id, user_id, role, text, answer.label if answer else None, tool,
               json.dumps(_marked(case_id, answer.sources[:100])) if answer else "[]", json.dumps(answer.other, ensure_ascii=False) if answer and answer.other else None)
        db.run("UPDATE cases SET last_activity = now() WHERE id = %s", case_id)

    def audit(self, case_id, user_id, action, files, model_info):
        name = db.one("SELECT username FROM users WHERE id = %s", user_id)["username"]
        db.audit(name, f"asked: {action}", case_id, ", ".join(files), _model_name(model_info))


def _model_name(info=None) -> str:
    try:
        info = info or model.info
    except ModelUnavailable:
        return ""
    return f"{info.name} {info.version} {info.sha256}"


store = Store()


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    lang: Literal["en", "ta"] | None = None


class Button(BaseModel):
    tool: str
    lang: Literal["en", "ta"] = "en"
    subject: tuple[Literal["P", "A", "I", "N", "H"], str] | None = None
    other: tuple[Literal["P", "A", "I", "N", "H"], str] | None = None


@app.get("/api/cases/{case_id}/messages")
def messages(before: int = 2**62, case: dict = Depends(own_case)):
    """The latest 500, or the 500 before a given one."""
    log(case, "opened chat history")
    return db.query("SELECT * FROM (SELECT id, at, role, text, label, tool, sources, other FROM messages WHERE case_id = %s AND user_id = %s AND id < %s ORDER BY id DESC LIMIT 500) m ORDER BY id", case["id"], case["user"]["id"], before)


def _last(case: dict) -> list[dict]:
    return db.query("SELECT * FROM (SELECT id, at, role, text, label, tool, sources, other FROM messages WHERE case_id = %s AND user_id = %s ORDER BY id DESC LIMIT 2) m ORDER BY id", case["id"], case["user"]["id"])


@app.post("/api/cases/{case_id}/speech")
def speech(lang: Literal["en", "ta"] = Form(), file: UploadFile = File(), case: dict = Depends(own_case)):
    """Speech to text for the question box. The recording is neither saved nor asked: the officer reads the words first."""
    try:
        return {"text": model.transcribe(file.file.read(1_100_000), lang)}
    except NotHeard:
        refuse(422, "not_heard")
    except ModelUnavailable:
        refuse(503, "speech")


@app.post("/api/cases/{case_id}/ask")
def ask(q: Question, case: dict = Depends(own_case)):
    wanted = _Documents(case)
    chat.ask(case["id"], case["user"]["id"], q.text, store, model, q.lang, wanted)
    said = _last(case)
    if wanted.plan:
        said[-1]["document"] = wanted.plan
    return said


class _Documents:
    """What the officer asked to have written, for the form that opens under the reply."""

    def __init__(self, case: dict):
        self.case, self.plan, self.asked = case, None, docask.asked

    def prepare(self, question, q, lang, earlier, dates) -> str:
        case = self.case
        p = docask.plan(case["id"], case["user"]["id"], question, q, lang, earlier, dates)
        t = db.one("SELECT * FROM templates WHERE id = %s", p["template_id"])
        filled = docs.prepare(case, case["user"], t, p["values"], p["subject"])
        self.plan = {"template_id": t["id"], "subject": p["subject"], "values": p["values"], "lang": lang, "ready": p["sure"] and all(filled.values())}
        return "doc_ready" if self.plan["ready"] else "doc_form"


@app.post("/api/cases/{case_id}/press")
def press(b: Button, case: dict = Depends(own_case)):
    if b.tool not in REGISTRY:
        refuse(404, "not_found")
    item = lambda x: Item(*x) if x else None
    chat.press(case["id"], case["user"]["id"], b.tool, b.lang, store, model, item(b.subject), item(b.other))
    return _last(case)


# ---------- the case screens ----------

@app.get("/api/cases/{case_id}/transactions")
def transactions(q: str = Query("", max_length=80), case: dict = Depends(own_case)):
    text = re.sub(r"[₹,]", "", q).strip()
    sql, args = "", []
    if text:
        sql = " AND (t.account LIKE %s OR t.narration ILIKE %s OR t.debit::text LIKE %s OR t.credit::text LIKE %s)"
        args = [f"%{text}%", f"%{text}%", f"{text}%", f"{text}%"]
    rows = db.query("SELECT t.id, t.account, t.date, t.time, t.narration, t.debit, t.credit, t.balance, t.mode, t.case_id, f.path AS file, t.row_no, t.page FROM tx t JOIN source_files f ON f.id = t.file_id "
                    f"WHERE t.case_id = %s{sql} ORDER BY greatest(t.debit, t.credit) DESC, t.debit IS NULL, t.id LIMIT 200", case["id"], *args)
    log(case, "searched transactions", ", ".join(sorted({r["file"] for r in rows})))
    return rows


@app.get("/api/cases/{case_id}/trail")
def money_trail(transaction: int | None = None, file: str | None = None, row_no: int | None = None, page: int | None = None, case: dict = Depends(own_case)):
    """Follows one payment, given by its number or by the record it came from. Without either, the largest first payment."""
    book = Book(case["id"])
    if file is not None:
        transaction = next((t["id"] for t in book.rows.values() if (t["file"], t["row_no"], t["page"]) == (file, row_no, page)), -1)
    if transaction is None:
        first = next(iter(book.roots()), None)
        if not first:
            return None
        transaction = first["id"]
    if transaction not in book.rows:
        refuse(404, "not_found")
    t = trail(case["id"], transaction, book)
    log(case, "viewed money trail", ", ".join(sorted({p["file"] for e in t["edges"] for p in e["proof"]})))
    return t


@app.get("/api/cases/{case_id}/graph")
def case_graph(case: dict = Depends(own_case)):
    log(case, "viewed case graph")
    return graph.graph(case["id"])


@app.get("/api/cases/{case_id}/path")
def path(a: str, b: str, case: dict = Depends(own_case)):
    log(case, "checked a connection")
    return graph.path(case["id"], a, b)


@app.get("/api/cases/{case_id}/proof")
def proof(link: str, offset: int = 0, case: dict = Depends(own_case)):
    try:
        rows = graph.proof(case["id"], link, max(offset, 0))
    except (ValueError, KeyError):
        refuse(404, "not_found")
    log(case, "viewed records of a link", ", ".join(sorted({r["file"] for r in rows})))
    return rows


@app.get("/api/cases/{case_id}/profile")
def profile(kind: Literal["phone", "imei", "account"], value: str, case: dict = Depends(own_case)):
    p = graph.profile(case["id"], kind, value)
    log(case, "viewed profile", ", ".join(sorted({r["file"] for r in p["records"]})))
    return p


@app.get("/api/cases/{case_id}/preview")
def preview(kind: Literal["phone", "imei", "account"], value: str, file: str | None = None, at: int = 0, case: dict = Depends(own_case)):
    p = graph.preview(case["id"], kind, value, file, at) or refuse(404, "not_found")
    log(case, "viewed record", p["file"])
    return p


def _rows(text: str) -> set[tuple[int | None, int]]:
    """"1:7,1:9" is rows 7 and 9 of page 1. ":7" is row 7 of a file without pages."""
    try:
        return {(int(p) if p else None, int(n)) for p, n in (x.split(":") for x in text.split(",")[:200])}
    except ValueError:
        refuse(422, "not_found")


@app.get("/api/cases/{case_id}/preview-rows")
def preview_rows(file: str, rows: str, at: int = 0, case: dict = Depends(own_case)):
    p = graph.preview_rows(case["id"], file, _rows(rows), at) or refuse(404, "not_found")
    log(case, "viewed record", file)
    return p


@app.get("/api/cases/{case_id}/page-image")
def page_image(file: str, page: int, value: str | None = None, rows: str | None = None, case: dict = Depends(own_case)):
    picture = graph.page_image(case["id"], file, page, value, _rows(rows) if rows else None) or refuse(404, "not_found")
    log(case, "viewed record", file)
    return Response(picture, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/cases/{case_id}/matches")
def case_matches(case: dict = Depends(own_case)):
    found = graph.matches(case["id"])
    log(case, "viewed shared records", ", ".join(sorted({r["file"] for m in found for r in [*m["here"], *m["there"]]})))
    return found


@app.get("/api/cases/{case_id}/row")
def row(file: str, row_no: int | None = None, page: int | None = None, case: dict = Depends(own_case)):
    """The original text of one record, as it was in the file."""
    f = db.one("SELECT id, path, sha256, changed, read_at, ocr FROM source_files WHERE case_id = %s AND path = %s", case["id"], file)
    if not f:
        refuse(404, "not_found")
    for table in ("calls", "transactions", "ip_sessions", "subscribers", "accounts"):
        r = db.one(f"SELECT raw FROM {table} WHERE file_id = %s AND row_no IS NOT DISTINCT FROM %s AND page IS NOT DISTINCT FROM %s LIMIT 1", f["id"], row_no, page)
        if r:
            log(case, "viewed record", file)
            return {**f, "row_no": row_no, "page": page, "raw": r["raw"]}
    refuse(404, "not_found")


# ---------- documents ----------

@app.get("/api/templates")
def templates(user: dict = Depends(io)):
    rows = db.query("SELECT id, owner, name, kind, lang, filename, content FROM templates WHERE owner = %s OR owner IS NULL ORDER BY owner NULLS LAST, id", user["id"])
    return [{**{k: v for k, v in t.items() if k not in ("content", "owner")}, "mine": t["owner"] is not None, "fields": docs.fields(t["filename"], bytes(t["content"]))} for t in rows]


@app.post("/api/templates")
def add_template(name: str = Form(min_length=1, max_length=80), kind: Literal["report", "letter", "email"] = Form(), lang: Literal["en", "ta"] = Form(), file: UploadFile = File(), user: dict = Depends(io)):
    content = file.file.read(5_000_001)
    if len(content) > 5_000_000:
        refuse(422, "template", reason="The template is larger than 5 MB")
    try:
        new = docs.add_template(user["id"], name, kind, lang, file.filename or "", content)
    except docs.BadTemplate as e:
        refuse(422, "template", reason=str(e))
    db.audit(user["username"], "added template", files=file.filename or "")
    return {"id": new}


class NewDocument(BaseModel):
    template_id: int
    title: str = Field("", max_length=80)
    values: dict[str, str] = {}
    subject: dict[Literal["kind", "value"], str] | None = None
    chat: Literal["en", "ta"] | None = None       # asked for in the chat, so the chat keeps a note of it


def _template(d: NewDocument, case: dict) -> dict:
    t = db.one("SELECT * FROM templates WHERE id = %s AND (owner = %s OR owner IS NULL)", d.template_id, case["user"]["id"])
    if not t:
        refuse(404, "not_found")
    return t


@app.post("/api/cases/{case_id}/documents/fields")
def document_fields(d: NewDocument, case: dict = Depends(own_case)):
    log(case, "prepared document")
    return docs.prepare(case, case["user"], _template(d, case), d.values, d.subject)


@app.post("/api/cases/{case_id}/documents")
def create_document(d: NewDocument, case: dict = Depends(own_case)):
    t = _template(d, case)
    try:
        rows = docs.create(case, case["user"], t, d.title or t["name"], d.values, d.subject)
    except docs.Missing as e:
        refuse(422, "missing", fields=e.fields)
    except docs.BadTemplate as e:
        refuse(422, "template", reason=str(e))
    log(case, "created document", "; ".join(f"{Path(r['path']).name} {r['sha256']}" for r in rows), _model_name())
    if d.chat:
        v, second = str(rows[0]["version"]), "ta" if d.chat == "en" else "en"
        note = Answer(message("doc_made", d.chat, version=v), [], other={"lang": second, "text": message("doc_made", second, version=v)})
        store.save_message(case["id"], case["user"]["id"], "assistant", note.text, "document_made", note)
    return [{k: r[k] for k in ("id", "title", "version", "format", "sha256")} for r in rows]


@app.get("/api/cases/{case_id}/documents")
def documents(case: dict = Depends(own_case)):
    return db.query("SELECT d.id, d.title, d.kind, d.version, d.format, d.sha256, d.at, u.username AS author FROM documents d JOIN users u ON u.id = d.author WHERE case_id = %s ORDER BY d.at DESC, d.id", case["id"])


@app.get("/api/cases/{case_id}/documents/{doc_id}")
def download(doc_id: int, case: dict = Depends(own_case)):
    d = db.one("SELECT * FROM documents WHERE id = %s AND case_id = %s", doc_id, case["id"])
    if not d or not Path(d["path"]).is_file():
        refuse(404, "not_found")
    if intake.sha256(Path(d["path"])) != d["sha256"]:
        refuse(409, "document_changed")
    log(case, "exported document", f"{Path(d['path']).name} {d['sha256']}")
    return FileResponse(d["path"], filename=Path(d["path"]).name)


# ---------- moving a case to another computer ----------

class SharePassword(BaseModel):
    password: str = Field(min_length=10, max_length=200)


@app.post("/api/cases/{case_id}/share")
def share_case(p: SharePassword, case: dict = Depends(own_case)):
    try:
        blob = share.pack(case["id"], case["user"]["id"], p.password)
    except FileNotFoundError:
        refuse(422, "folder")
    except share.TooLarge:
        refuse(422, "too_large")
    log(case, "shared case", hashlib.sha256(blob).hexdigest())
    name = re.sub(r"[^A-Za-z0-9-]+", "-", case["crime_no"]).strip("-") or "case"
    return Response(blob, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{name}.casefile"'})


@app.post("/api/case-import")
def receive_case(password: str = Form(max_length=200), file: UploadFile = File(), user: dict = Depends(io)):
    blob = file.file.read(share.LIMIT + 1)
    if len(blob) > share.LIMIT:
        refuse(422, "too_large")
    try:
        case_id = share.unpack(blob, password, user["id"])
    except share.BadPackage:
        refuse(422, "bad_package")
    db.audit(user["username"], "received case", case_id, hashlib.sha256(blob).hexdigest())
    return {"id": case_id}


_ui = db.ROOT / "ui" / "dist"
if _ui.is_dir():
    app.mount("/", StaticFiles(directory=_ui, html=True))
