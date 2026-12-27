"""Reads scanned and photographed papers on this computer (OCR). It runs only when the officer asks for it.

What is read is kept in ocr_pages, never in the evidence file. The rest of the app uses it like any other
file: rows(f) gives the same rows as parse.read_rows. Printed Latin letters and digits only: no Tamil, no handwriting.
"""
import itertools
import json
import math
import re
import statistics
import threading
from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

from app import db, parse

KINDS = ("scanned PDF", "image")
SIDE = 2300                 # longest side of the picture that is read: about 200 dots per inch for A4
_wake = threading.Event()


# ---------- the picture of a page ----------

def page_count(path: Path, kind: str) -> int:
    if kind == "scanned PDF":
        with pypdfium2.PdfDocument(path) as pdf:
            return len(pdf)
    with Image.open(path) as im:
        return getattr(im, "n_frames", 1)


def picture(path: Path, kind: str, page: int, turn: int = 0) -> Image.Image:
    """page counts from 1. turn: degrees the paper had to be turned to read it."""
    if kind == "scanned PDF":
        with pypdfium2.PdfDocument(path) as pdf:
            sheet = pdf[page - 1]
            im = sheet.render(scale=SIDE / max(sheet.get_size())).to_pil().convert("RGB")
    else:
        with Image.open(path) as f:
            f.seek(page - 1)
            im = ImageOps.exif_transpose(f).convert("RGB")
    im.thumbnail((SIDE, SIDE))
    return im.rotate(turn, expand=True) if turn else im


# ---------- from words on a page to rows ----------

def _tidy(text: str) -> str:
    """The reader often loses the space after a label. Letters and digits are never changed."""
    return " ".join(re.sub(r"^([A-Za-z][A-Za-z /'().]{1,40}):(?=\S)", r"\1: ", text.strip()).split())


def spaced(text: str, letters: list, grey) -> str:
    """The reader also loses spaces between words, but it knows where each letter is, so the gaps are measured in the picture.
    letters: the corners of every letter. Never between two digits: a 1 is thin, and a number must stay whole."""
    plain = text.replace(" ", "")
    if len(letters) != len(plain):
        return text
    middle = [sum(p[0] for p in b) / 4 for b in letters]
    height = math.dist(letters[0][0], letters[0][3])
    out, at = plain[0], 1
    for i in range(1, len(plain)):
        a, b, had = plain[i - 1], plain[i], text[at] == " "
        at += 1 + had
        if not had and a.isalnum() and b.isalnum() and (a + b).isascii() and "1" not in a + b and not (a.isdigit() and b.isdigit()):
            y0, y1 = (int(f(p[1] for x in letters[i - 1:i + 1] for p in x)) for f in (min, max))
            more = 0.1 * height         # the places of the letters are not exact
            part = grey[max(y0, 0):y1, max(int(middle[i - 1] - more), 0):int(middle[i] + more) + 1]
            if part.size:
                paper, ink = int(part.max()), int(part.min())
                empty = "".join("." if v > paper - 0.5 * (paper - ink) else "#" for v in part.min(axis=0))
                had = max(map(len, empty.strip(".").split("#"))) > 0.2 * height
        out += " " * had + b
    return out


def _join(lines: list[str]) -> tuple[str, bool]:
    """A text that runs over several lines -> (one line, is it sure). A long number is cut anywhere, so its parts belong together."""
    text, sure = lines[0], True
    for more in lines[1:]:
        number = text[-1:].isdigit() and more[:1].isdigit()
        sure = sure and not (text[-1:].isalnum() and more[:1].isalnum() and (text[-1:].isdigit() or more[:1].isdigit()))
        text += ("" if number else " ") + more
    return text, sure


def layout(found: list, size: tuple[int, int], columns: list | None = None) -> tuple[list[list[dict]], list | None]:
    """[(four corners, text, confidence 0-1)] -> rows of cells {t: text, c: percent, b: box as parts of the page}, and the
    columns of the table for the next page. A row's cells line up with the heading, so an empty cell stays empty."""
    if not found:
        return [], columns
    wide = [p for p, _, _ in found if p[1][0] - p[0][0] > 4 * abs(p[3][1] - p[0][1])] or [p for p, _, _ in found]
    tilt = statistics.median(math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0]) for p in wide)
    sin, cos = math.sin(-tilt), math.cos(-tilt)
    height = statistics.median(math.dist(p[0], p[3]) for p, _, _ in found)
    words = []
    for p, text, sure in found:
        flat = [(x * cos - y * sin, x * sin + y * cos) for x, y in p]
        xs, ys = [q[0] for q in p], [q[1] for q in p]
        words.append({"x0": min(q[0] for q in flat), "x1": max(q[0] for q in flat), "y": sum(q[1] for q in flat) / 4,
                      "cell": {"t": _tidy(text), "c": int(sure * 100), "b": [round(v, 4) for v in (min(xs) / size[0], min(ys) / size[1], max(xs) / size[0], max(ys) / size[1])]}})
    # Left to right, each word joins the line whose last word is level with it, so a bent page still gives whole lines.
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["x0"]):
        near = min(lines, key=lambda l: abs(l[-1]["y"] - w["y"]), default=None)
        if near and abs(near[-1]["y"] - w["y"]) < 0.6 * height and near[-1]["x1"] < w["x0"] + height:
            near.append(w)
        else:
            lines.append([w])
    lines.sort(key=lambda l: statistics.mean(w["y"] for w in l))

    head = parse.find_header([(0, None, [w["cell"]["t"] for w in l]) for l in lines])
    start = head[1] if head else -1
    if head:
        columns = [(w["x0"] / size[0], w["x1"] / size[0]) for w in lines[start]]
    out = [[w["cell"] for w in l] for l in lines[:start + 1]]
    if not columns:
        return [[w["cell"] for w in l] for l in lines], None

    def column(w) -> int:
        a, b = w["x0"] / size[0], w["x1"] / size[0]
        return max(range(len(columns)), key=lambda i: (max(min(b, columns[i][1]) - max(a, columns[i][0]), 0), -min(abs(a - columns[i][0]), abs(b - columns[i][1]))))

    body = []
    for l in lines[start + 1:]:
        cells: dict[int, list] = {}
        for w in l:
            cells.setdefault(column(w), []).append(w)
        body.append({"y": l[0]["y"], "cells": cells})
    # A long text runs over several lines. A line with only that column belongs to the nearest row.
    whole = [r for r in body if 0 in r["cells"] and len(r["cells"]) > 2]
    for r in [r for r in body if len(r["cells"]) == 1 and 0 not in r["cells"]]:
        to = min(whole, key=lambda x: abs(x["y"] - r["y"]), default=None)
        if to and abs(to["y"] - r["y"]) < 2.2 * height:
            i, more = next(iter(r["cells"].items()))
            to["cells"].setdefault(i, []).extend(more)
            body.remove(r)
    for r in body:
        row = []
        for i in range(len(columns)):
            ws = sorted(r["cells"].get(i, []), key=lambda w: (round((w["y"] - r["y"]) / height), w["x0"]))
            boxes = [w["cell"]["b"] for w in ws]
            level = [" ".join(w["cell"]["t"] for w in g) for _, g in itertools.groupby(ws, key=lambda w: round((w["y"] - r["y"]) / height))]
            text, sure = _join(level) if ws else ("", True)
            row.append({"t": text, "c": min(w["cell"]["c"] for w in ws), **({} if sure else {"cut": True}),
                        "b": [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]} if ws else {"t": "", "c": 100, "b": None})
        out.append(row)
    return out, columns


def low(cell: dict, limit: int) -> bool:
    """Must the officer look at it? "cut": a number that ran over two lines. 108.711.00 is a comma read as a dot, however sure the reader was."""
    return bool(cell["t"]) and not cell.get("ok") and (cell["c"] < limit or "cut" in cell or bool(re.fullmatch(r"\d+\.\d{3}\.\d{2}", cell["t"])))


# ---------- reading ----------

class Reader:
    """The two small ONNX models that come inside the rapidocr package. Nothing is downloaded or sent."""

    def __init__(self):
        import onnxruntime
        from rapidocr_onnxruntime import RapidOCR
        onnxruntime.disable_telemetry_events()
        self._engine = RapidOCR()

    def _see(self, im: Image.Image) -> list:
        import numpy
        grey = numpy.asarray(im.convert("L"))
        seen = self._engine(numpy.asarray(im)[:, :, ::-1], use_cls=False, return_word_box=True)[0] or []
        return [(p, spaced(t, letters, grey), float(c)) for p, t, c, letters, *_ in seen if t.strip()]

    def read(self, im: Image.Image) -> tuple[list, int]:
        """-> (words, degrees the page had to be turned)"""
        best, best_score = ([], 0), -1.0
        for turn in (0, 180, 90, 270):          # nearly always the first; the others are for a paper held sideways or upside down
            words = self._see(im.rotate(turn, expand=True) if turn else im)
            upright = sum(math.dist(p[0], p[3]) <= math.dist(p[0], p[1]) for p, _, _ in words) > len(words) / 2
            score = sum(c * len(t) for _, t, c in words) / sum(len(t) for _, t, _ in words) if upright else 0.0
            if score > best_score:
                best, best_score = (words, turn), score
            if score >= 0.85:
                break
        return best


def ask(case_id: int, file_id: int) -> str | None:
    f = db.one("UPDATE source_files SET status = 'to read', reason = '' WHERE id = %s AND case_id = %s AND status = 'needs OCR' RETURNING path", file_id, case_id)
    _wake.set()
    return f and f["path"]


def _give_up(f: dict, reason: str) -> None:
    db.run("UPDATE source_files SET status = 'needs OCR', reason = %s WHERE id = %s", reason, f["id"])


def read_file(f: dict, reader) -> None:
    """Page by page. Finished pages are kept, so an interrupted reading goes on where it stopped."""
    from app.intake import sha256
    path = Path(db.one("SELECT folder FROM cases WHERE id = %s", f["case_id"])["folder"]) / f["path"]
    try:
        if sha256(path) != f["sha256"]:
            db.run("UPDATE source_files SET changed = true WHERE id = %s", f["id"])
            return _give_up(f, "This file has changed since it was first read")
        pages = page_count(path, f["kind"])
    except Exception:
        return _give_up(f, "The file could not be opened")
    done, columns = {r["page"] for r in db.query("SELECT page FROM ocr_pages WHERE file_id = %s", f["id"])}, None
    for page in range(1, pages + 1):
        if page in done:
            continue
        db.run("UPDATE source_files SET reason = %s WHERE id = %s", f"Reading page {page} of {pages}", f["id"])
        turn, found = 0, []
        try:
            im = picture(path, f["kind"], page)
            words, turn = reader.read(im)
            size = im.size if turn % 180 == 0 else im.size[::-1]
            found, columns = layout(words, size, columns)
        except Exception:           # one bad page must not stop the rest; it is kept empty, for the officer to see
            pass
        cells = [c for r in found for c in r if c["t"]]
        sure = round(sum(c["c"] * len(c["t"]) for c in cells) / max(sum(len(c["t"]) for c in cells), 1))
        db.run("INSERT INTO ocr_pages (case_id, file_id, page, turn, confidence, rows) VALUES (%s, %s, %s, %s, %s, %s)", f["case_id"], f["id"], page, turn % 360, sure, json.dumps(found, ensure_ascii=False).replace("\\u0000", ""))
    if not any(r for r in rows(f)):
        db.run("DELETE FROM ocr_pages WHERE file_id = %s", f["id"])
        return _give_up(f, "No text was found. Scan it again, straight and in good light")
    settle(f["id"])


def settle(file_id: int) -> str:
    """After reading or checking: is anything left for the officer to look at, and what kind of record is it?"""
    limit = db.setting("ocr_percent")
    pages = db.query("SELECT page, confidence, checked, rows FROM ocr_pages WHERE file_id = %s", file_id)
    open_pages = [p for p in pages if not p["checked"] and (not p["rows"] or any(low(c, limit) for r in p["rows"] for c in r))]
    status = "check" if open_pages else "ready"
    db.run("UPDATE source_files SET status = %s, reason = '', record_type = %s, ocr = %s WHERE id = %s", status, parse.detect_rows(rows({"id": file_id}), "image"), min(p["confidence"] for p in pages), file_id)
    return status


def rows(f: dict) -> list[tuple[int, int, list[str]]]:
    """The same shape as parse.read_rows: (row, page, cells)."""
    return [(n, p["page"], [c["t"] for c in r]) for p in db.query("SELECT page, rows FROM ocr_pages WHERE file_id = %s ORDER BY page", f["id"]) for n, r in enumerate(p["rows"], 1)]


def correct(f: dict, page: int, changes: list[dict]) -> str | None:
    """The officer has looked at a page. Each change is {row, cell, text}; what the reader saw is kept beside it."""
    with db.connect() as c:
        p = c.execute("SELECT id, rows FROM ocr_pages WHERE file_id = %s AND page = %s FOR UPDATE", (f["id"], page)).fetchone()
        if not p:
            return None
        for x in changes:
            if not (0 <= x["row"] < len(p["rows"]) and 0 <= x["cell"] < len(p["rows"][x["row"]])):
                return None
            cell = p["rows"][x["row"]][x["cell"]]
            cell.setdefault("was", cell["t"])
            cell["t"] = " ".join(x["text"].replace("\0", "").split())
        for cell in (c for r in p["rows"] for c in r):
            cell["ok"] = True
        c.execute("UPDATE ocr_pages SET rows = %s, checked = true WHERE id = %s", (json.dumps(p["rows"], ensure_ascii=False), p["id"]))
    was = f["status"]
    status = settle(f["id"])
    if was == "imported" and status == "ready":         # its records must follow the corrected text
        db.run("UPDATE source_files SET status = %s, record_type = %s WHERE id = %s", "queued" if changes else was, f["record_type"], f["id"])
        from app import intake
        intake.wake()
    return status


def work_once(reader) -> bool:
    f = db.one("UPDATE source_files SET status = 'reading' WHERE id = (SELECT id FROM source_files WHERE status = 'to read' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *")
    if not f:
        return False
    try:
        read_file(f, reader() if callable(reader) else reader)
    except Exception as e:
        _give_up(f, f"Unexpected problem ({type(e).__name__})")
    return True


def start_worker() -> None:
    db.run("UPDATE source_files SET status = 'to read' WHERE status = 'reading'")        # resume after a restart

    mine = db._pool

    def loop():
        while db._pool is mine:          # a worker never touches files in another database
            _wake.clear()
            kept = []           # the models are loaded for the first file and let go after the last

            def reader():
                if not kept:
                    kept.append(Reader())
                return kept[0]
            try:
                while work_once(reader):
                    pass
            except Exception:
                pass            # the database is restarting or closing; try again
            _wake.wait(5)
    threading.Thread(target=loop, daemon=True).start()
