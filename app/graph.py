"""Phones, handsets, accounts and other cases, and the records that link them."""
import hashlib
import io
import ipaddress
import re
from collections import defaultdict
from pathlib import Path

import pdfplumber
from PIL import ImageDraw

from app import db, ocr, parse

PAGE = 100
_ROW = "t.case_id, f.path AS file, f.sha256, f.changed, t.row_no, t.page, t.raw"


def other_cases(case_id: int) -> dict[int, str]:
    """The same officer's other cases, never anyone else's."""
    return {c["id"]: c["crime_no"] for c in db.query(
        "SELECT o.id, o.crime_no FROM cases c JOIN cases o ON o.owner = c.owner AND o.id <> c.id WHERE c.id = %s ORDER BY o.id", case_id)}


def graph(case_id: int) -> dict:
    nodes: dict[str, dict] = {}
    links: dict[str, dict] = {}

    def node(kind, value, label=None, service=False):
        nid = f"{kind}:{value}"
        nodes.setdefault(nid, {"id": nid, "kind": kind, "value": value, "label": label or value, "name": None, "service": service, "held": kind in ("imei", "case")})
        return nid

    def link(kind, a, b, count, first=None, last=None):
        if a > b:
            a, b = b, a
        lid = f"{kind}|{a}|{b}"
        old = links.get(lid)
        if old:         # the same calls seen from the other side: take the fuller record, do not add
            old["count"] = max(old["count"], count)
            old["first"], old["last"] = min(filter(None, (old["first"], first)), default=None), max(filter(None, (old["last"], last)), default=None)
        else:
            links[lid] = {"id": lid, "kind": kind, "source": a, "target": b, "count": count, "first": first, "last": last}

    for r in db.query("SELECT subject, other, other_kind, count(*) AS n, min(at) AS a, max(at) AS b FROM call WHERE case_id = %s AND subject <> other GROUP BY 1, 2, 3", case_id):
        s, o = node("phone", r["subject"]), node("phone", r["other"], service=r["other_kind"] == "service")
        nodes[s]["held"] = True
        link("called", s, o, r["n"], r["a"], r["b"])
    for r in db.query("""SELECT phone, i, count(*) AS n, min(at) AS a, max(at) AS b FROM (
            SELECT subject AS phone, left(imei, 14) AS i, at FROM call WHERE case_id = %s AND imei IS NOT NULL
            UNION ALL SELECT subject, left(imei, 14), started FROM ip_sessions WHERE case_id = %s AND imei IS NOT NULL AND subject IS NOT NULL
            UNION ALL SELECT phone, left(imei, 14), NULL FROM subscribers WHERE case_id = %s AND imei IS NOT NULL) x GROUP BY 1, 2""", case_id, case_id, case_id):
        link("handset", node("phone", r["phone"]), node("imei", r["i"]), r["n"], r["a"], r["b"])
    for r in db.query("SELECT number, phone, holder FROM accounts WHERE case_id = %s ORDER BY id", case_id):
        a = node("account", r["number"])
        nodes[a].update(held=True, name=nodes[a]["name"] or r["holder"])
        if r["phone"]:
            link("registered", node("phone", r["phone"]), a, 1)
    for r in db.query("SELECT phone, name FROM subscribers WHERE case_id = %s ORDER BY id", case_id):
        nodes[node("phone", r["phone"])]["name"] = r["name"]
    for r in db.query("SELECT DISTINCT party_account AS n FROM transactions WHERE case_id = %s AND party_account ~ '^\\d+$'", case_id):
        node("account", r["n"])

    others = other_cases(case_id)
    values = {k: [n["value"] for n in nodes.values() if n["kind"] == k and not n["service"]] for k in ("phone", "imei", "account")}
    for kind, vs in values.items():
        if others and vs:
            for r in db.query("SELECT case_id, value, count(*) AS n FROM identifiers WHERE case_id = ANY(%s) AND kind = %s AND value = ANY(%s) GROUP BY 1, 2", list(others), kind, vs):
                link("case", f"{kind}:{r['value']}", node("case", str(r["case_id"]), others[r["case_id"]]), r["n"])
    return {"nodes": list(nodes.values()), "links": list(links.values())}


def path(case_id: int, a: str, b: str, longest: int = 6) -> list[dict] | None:
    """The shortest chain of recorded links between two items. None if there is none."""
    g = graph(case_id)
    skip = {n["id"] for n in g["nodes"] if n["service"] or n["kind"] == "case"}
    near = defaultdict(list)
    for x in g["links"]:
        if not {x["source"], x["target"]} & skip:
            near[x["source"]].append((x["target"], x))
            near[x["target"]].append((x["source"], x))
    came: dict = {a: None}
    edge = [a]
    for _ in range(longest):
        edge = [n for at in edge for n, x in sorted(near[at], key=lambda p: -p[1]["count"]) if n not in came and not came.update({n: (at, x)})]
        if b in came:
            break
    if b not in came or a == b:
        return None
    steps = []
    while came[b]:
        b, x = came[b]
        steps.append(x)
    return steps[::-1]


def proof(case_id: int, link_id: str, offset: int = 0, limit: int = PAGE) -> list[dict]:
    """The original rows behind one link."""
    kind, *ends = link_id.split("|")
    if len(ends) != 2:
        raise ValueError(link_id)
    at = dict(e.split(":", 1) for e in ends)
    page = f" LIMIT {int(limit)} OFFSET {int(offset)}"
    if kind == "called":
        a, b = (e.split(":", 1)[1] for e in ends)
        return db.query(f"SELECT {_ROW} FROM call t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s AND ((subject = %s AND other = %s) OR (subject = %s AND other = %s)) ORDER BY t.at, t.id" + page,
                        case_id, a, b, b, a)
    if kind == "handset":
        return db.query(f"""SELECT {_ROW} FROM (SELECT case_id, file_id, row_no, page, raw, at FROM call WHERE case_id = %s AND subject = %s AND left(imei, 14) = %s
            UNION ALL SELECT case_id, file_id, row_no, page, raw, started FROM ip_sessions WHERE case_id = %s AND subject = %s AND left(imei, 14) = %s
            UNION ALL SELECT case_id, file_id, row_no, page, raw, NULL FROM subscribers WHERE case_id = %s AND phone = %s AND left(imei, 14) = %s) t
            JOIN source_files f ON f.id = t.file_id ORDER BY t.at NULLS FIRST, t.file_id, t.row_no""" + page, *(case_id, at["phone"], at["imei"]) * 3)
    if kind == "registered":
        return db.query(f"SELECT {_ROW} FROM accounts t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s AND number = %s AND phone = %s ORDER BY t.id" + page,
                        case_id, at["account"], at["phone"])
    if kind == "case":
        other = int(at.pop("case"))
        if other not in other_cases(case_id):
            raise ValueError(link_id)
        (k, v), = at.items()
        return rows_for(other, k, v, offset, limit)
    raise ValueError(link_id)


def rows_for(case_id: int, kind: str, value: str, offset: int = 0, limit: int = PAGE) -> list[dict]:
    return db.query(f"SELECT DISTINCT {_ROW} FROM identifiers t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s AND t.kind = %s AND t.value = %s "
                    f"ORDER BY f.path, t.row_no LIMIT {int(limit)} OFFSET {int(offset)}", case_id, kind, value)


def matches(case_id: int) -> list[dict]:
    """Anything this case shares with the officer's other cases, with a record from each side.
    Names and IP addresses can belong to different people, so they are only leads."""
    others = other_cases(case_id)
    if not others:
        return []
    found = db.query("""WITH mine AS (SELECT DISTINCT kind, value FROM identifiers WHERE case_id = %s)
        SELECT o.kind, o.value, o.case_id AS other, count(*) AS n FROM identifiers o JOIN mine USING (kind, value)
        WHERE o.case_id = ANY(%s) GROUP BY 1, 2, 3 ORDER BY o.kind IN ('name', 'ip'), 1, 2, 3 LIMIT 500""", case_id, list(others))
    out = []
    for m in found:
        if m["kind"] == "ip" and ipaddress.ip_address(m["value"]).is_loopback:
            continue
        out.append({"kind": m["kind"], "value": m["value"], "case_id": m["other"], "crime_no": others[m["other"]], "count": m["n"], "verify": m["kind"] in ("name", "ip"),
                    "here": rows_for(case_id, m["kind"], m["value"], limit=1), "there": rows_for(m["other"], m["kind"], m["value"], limit=1)})
    return out


def profile(case_id: int, kind: str, value: str) -> dict:
    """Everything on record about one phone, handset or account."""
    out: dict = {"kind": kind, "value": value, "subscribers": [], "accounts": [], "handsets": [], "phones": [], "sessions": [], "days": []}
    cols = "t.*, f.path AS file"
    if kind == "phone":
        out["subscribers"] = db.query(f"SELECT {cols} FROM subscribers t JOIN source_files f ON f.id = file_id WHERE t.case_id = %s AND phone = %s ORDER BY t.id", case_id, value)
        out["accounts"] = db.query(f"SELECT {cols} FROM accounts t JOIN source_files f ON f.id = file_id WHERE t.case_id = %s AND phone = %s ORDER BY t.id", case_id, value)
        out["calls"] = db.one("SELECT count(*) AS n, count(DISTINCT other) AS contacts, min(at) AS first, max(at) AS last, sum(duration) AS seconds FROM call WHERE case_id = %s AND subject = %s", case_id, value)
        out["handsets"] = db.query("SELECT left(imei, 14) AS imei, count(*) AS n, min(at) AS first, max(at) AS last FROM call WHERE case_id = %s AND subject = %s AND imei IS NOT NULL GROUP BY 1 ORDER BY 2 DESC", case_id, value)
        out["days"] = db.query("SELECT at::date AS day, count(*) AS n, min(at) AS first, max(at) AS last FROM call WHERE case_id = %s AND subject = %s GROUP BY 1 ORDER BY 1", case_id, value)
        out["sessions"] = db.query(f"SELECT {cols} FROM ip_sessions t JOIN source_files f ON f.id = file_id WHERE t.case_id = %s AND subject = %s ORDER BY started LIMIT 200", case_id, value)
    elif kind == "imei":
        out["phones"] = db.query("SELECT subject AS phone, count(*) AS n, min(at) AS first, max(at) AS last FROM call WHERE case_id = %s AND left(imei, 14) = %s GROUP BY 1 ORDER BY 2 DESC", case_id, value)
    elif kind == "account":
        out["accounts"] = db.query(f"SELECT {cols} FROM accounts t JOIN source_files f ON f.id = file_id WHERE t.case_id = %s AND number = %s ORDER BY t.id", case_id, value)
        out["money"] = db.one("SELECT count(*) AS n, sum(credit) AS credit, sum(debit) AS debit FROM tx WHERE case_id = %s AND account = %s", case_id, value)
    out["records"] = rows_for(case_id, kind, value, limit=50)
    out["cases"] = [{"case_id": c, "crime_no": no, "rows": rows} for c, no in other_cases(case_id).items() if (rows := rows_for(c, kind, value, limit=5))]
    return out


# ---------- the document an item is in ----------

def files_with(case_id: int, kind: str, value: str) -> list[dict]:
    """The files that mention an item: its own form, statement or call record first, then the ones that mention it most."""
    own = {"phone": "SELECT file_id FROM subscribers WHERE case_id = %(c)s AND phone = %(v)s UNION SELECT file_id FROM calls WHERE case_id = %(c)s AND subject = %(v)s",
           "account": "SELECT file_id FROM accounts WHERE case_id = %(c)s AND number = %(v)s", "imei": "SELECT NULL::int"}[kind]
    with db.connect() as con:
        return con.execute(f"""SELECT f.id, f.path AS file, f.kind, f.sha256, f.record_type, count(DISTINCT (i.page, i.row_no)) AS n, f.id IN ({own}) AS own
            FROM identifiers i JOIN source_files f ON f.id = i.file_id WHERE i.case_id = %(c)s AND i.kind = %(k)s AND i.value = %(v)s
            GROUP BY f.id ORDER BY 7 DESC NULLS LAST, f.record_type = 'CAF' DESC, 6 DESC, 2""", {"c": case_id, "k": kind, "v": value}).fetchall()


def _original(case_id: int, f: dict) -> Path | None:
    """The file on disk, if it is still exactly what was imported."""
    path = Path(db.one("SELECT folder FROM cases WHERE id = %s", case_id)["folder"]) / f["file"]
    try:
        with path.open("rb") as x:
            return path if hashlib.file_digest(x, "sha256").hexdigest() == f["sha256"] else None
    except OSError:
        return None


BEFORE, SHOWN = 3, 30


def preview(case_id: int, kind: str, value: str, file: str | None = None, at: int = 0) -> dict | None:
    """The part of a file around the row that mentions an item. at: which mention to start from."""
    files = files_with(case_id, kind, value)
    f = next((x for x in files if x["file"] == file), None) if file else next(iter(files), None)
    if not f:
        return None
    hits = {(r["page"], r["row_no"]) for r in db.query("SELECT DISTINCT page, row_no FROM identifiers WHERE case_id = %s AND file_id = %s AND kind = %s AND value = %s", case_id, f["id"], kind, value)}
    return {"files": [{k: x[k] for k in ("file", "record_type", "n")} for x in files], **_part(case_id, f, hits, at, value)}


def _imported(case_id: int, file: str) -> dict | None:
    return db.one("SELECT id, path AS file, kind, sha256, record_type FROM source_files WHERE case_id = %s AND path = %s AND status = 'imported'", case_id, file)


def preview_rows(case_id: int, file: str, rows: set[tuple[int | None, int]], at: int = 0) -> dict | None:
    """The part of a file around rows that are already known, such as the payments of a money trail."""
    f = _imported(case_id, file)
    return {"files": [{"file": f["file"], "record_type": f["record_type"], "n": len(rows)}], **_part(case_id, f, rows, at)} if f else None


def _read(path: Path, f: dict) -> list:
    return ocr.rows(f) if f["kind"] in ocr.KINDS else parse.read_rows(path, f["kind"])


def _part(case_id: int, f: dict, hits: set, at: int, value: str | None = None) -> dict:
    path = _original(case_id, f)
    rows = [{"row_no": n, "page": p, "cells": cells, "hit": (p, n) in hits} for n, p, cells in _read(path, f)] if path else []
    has = [bool(value) and value in re.sub(r"[^\d|]", "", "|".join(r["cells"])) for r in rows]
    if any(has) and not any(h and r["hit"] for h, r in zip(has, rows)):         # a statement gives the phone on another line than the account number
        for h, r in zip(has, rows):
            r["hit"] = h
    found = [i for i, r in enumerate(rows) if r["hit"]]
    at = min(max(at, 0), max(len(found) - 1, 0))
    start = max(found[at] - BEFORE, 0) if found else 0
    part, head = rows[start:start + SHOWN], parse.find_header([(r["row_no"], r["page"], r["cells"]) for r in rows])
    if head and head[1] < start:
        part = [rows[head[1]], *part]
    later = next((k for k, i in enumerate(found) if i >= start + SHOWN), None)
    return {"file": f["file"], "pdf": f["kind"] == "native PDF" or f["kind"] in ocr.KINDS, "changed": path is None, "page": rows[found[at]]["page"] if found else None,
            "rows": part, "heading": head and rows[head[1]]["row_no"], "at": at, "total": len(found), "next": later}


def _row_box(page, cells: list[str]) -> dict | None:
    """Where a table row is printed: the line on which most of its cells are found."""
    lines = defaultdict(dict)
    for cell in {c.strip() for c in cells if len(c.strip()) > 3}:
        for m in page.search(re.escape(cell)):
            lines[round(m["top"] / 4)][cell] = m
    if not lines:
        return None
    best = max(lines.values(), key=len).values()
    return {"x0": min(m["x0"] for m in best) - 2, "x1": max(m["x1"] for m in best) + 2, "top": min(m["top"] for m in best) - 2, "bottom": max(m["bottom"] for m in best) + 2}


def paper(case_id: int, f: dict, page: int, value: str | None = None, rows: set | None = None) -> bytes | None:
    """The same for a scanned paper, where the places of the words are known from reading it."""
    path, p = _original(case_id, f), db.one("SELECT turn, rows FROM ocr_pages WHERE file_id = %s AND page = %s", f["id"], page)
    if not path or not p:
        return None
    im = ocr.picture(path, f["kind"], page, p["turn"])
    draw = ImageDraw.Draw(im, "RGBA")
    for n, row in enumerate(p["rows"], 1):
        cells = [c for c in row if c["b"] and ((page, n) in rows if rows else value and value in re.sub(r"[^\d|]", "", c["t"]))]
        if cells:
            box = [f(c["b"][i] for c in cells) * im.size[i % 2] + d for i, (f, d) in enumerate(((min, -4), (min, -4), (max, 4), (max, 4)))]
            draw.rectangle(box, fill=(255, 200, 40, 60), outline=(184, 88, 15), width=3)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def page_image(case_id: int, file: str, page: int, value: str | None = None, rows: set | None = None) -> bytes | None:
    """A picture of one PDF page with the item, or the rows, marked on it."""
    f = _imported(case_id, file)
    if f and f["kind"] in ocr.KINDS:
        return paper(case_id, f, page, value, rows)
    path = f and f["kind"] == "native PDF" and _original(case_id, f)
    if not path:
        return None
    with pdfplumber.open(path) as pdf:
        if not 1 <= page <= len(pdf.pages):
            return None
        p = pdf.pages[page - 1]
        ink = [x["bottom"] for x in (*p.chars, *p.rects, *p.lines)]
        if rows:
            found = list(filter(None, (_row_box(p, cells) for n, at, cells in parse.read_rows(path, f["kind"]) if at == page and (at, n) in rows)))
        else:
            found = p.search(re.escape(value)) if value else []
        if ink:         # without the empty rest of the page
            p = p.crop((p.bbox[0], p.bbox[1], p.bbox[2], min(max(ink) + 30, p.bbox[3])))
        picture = p.to_image(resolution=160)
        picture.draw_rects(found, fill=(255, 200, 40, 60), stroke=(184, 88, 15), stroke_width=2)
        out = io.BytesIO()
        picture.annotated.convert("RGB").save(out, "PNG")
        return out.getvalue()
