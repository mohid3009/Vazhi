"""Scanned papers: laying words out as rows, the officer's check, and the way into the case. One test reads a real picture."""

import time

import pypdfium2
import pytest

from app import db, graph, intake, main, ocr, parse, share
from app.ai.tools import Source
from sample.generate import _pdf
from tests.conftest import add_case

LINES = ["SYNTHETIC BANK OF TESTING", "Account Number: 700000004499", "Account Holder: Kumar Test"]
TABLE = [["Date", "Narration", "Debit", "Credit", "Balance"], ["12/11/2026", "UPI/611111111901/RAVI TEST", "", "50,000.00", "51,000.00"], ["13/11/2026", "ATM WDL", "4,000.00", "", "47,000.00"]]


def paper(folder, name="paper.png"):
    _pdf(folder / "x.pdf", LINES, TABLE)
    with pypdfium2.PdfDocument(folder / "x.pdf") as pdf:
        pdf[0].render(scale=200 / 72).to_pil().convert("RGB").rotate(1.2, expand=True, fillcolor="white").save(folder / name)
    (folder / "x.pdf").unlink()


def word(text, x, y, sure=0.99, w=None):
    w = w or 10 * len(text)
    return ([(x, y), (x + w, y), (x + w, y + 20), (x, y + 20)], text, sure)


def test_words_line_up_under_their_headings():
    words = [word("Account Number:700000004499", 10, 10), word("Date", 10, 60), word("Narration", 150, 60), word("Debit", 500, 60), word("Credit", 650, 60), word("Balance", 800, 60),
             word("12/11/2026", 10, 100), word("UPI/6111111", 150, 90), word("11901/RAVI TEST", 150, 112), word("50,000.00", 640, 100), word("51,000.00", 790, 100),
             word("13/11/2026", 10, 150), word("ATM WDL", 150, 150), word("4,000.00", 490, 150, 0.7), word("47,000.00", 790, 150)]
    rows, columns = ocr.layout(words, (1000, 1000))
    text = [[c["t"] for c in r] for r in rows]
    assert text == [["Account Number: 700000004499"], ["Date", "Narration", "Debit", "Credit", "Balance"],
                    ["12/11/2026", "UPI/611111111901/RAVI TEST", "", "50,000.00", "51,000.00"], ["13/11/2026", "ATM WDL", "4,000.00", "", "47,000.00"]]
    assert [c["t"] for r in rows for c in r if ocr.low(c, 95)] == ["UPI/611111111901/RAVI TEST", "4,000.00"]
    assert ocr.low({"t": "108.711.00", "c": 99}, 95) and not ocr.low({"t": "10.10.123.45", "c": 99}, 95)
    more, _ = ocr.layout([word("14/11/2026", 10, 10), word("INTEREST", 150, 10), word("10.00", 660, 10)], (1000, 1000), columns)       # the next page has no heading
    assert [c["t"] for c in more[0]] == ["14/11/2026", "INTEREST", "", "10.00", ""]


class Eyes:
    """Stands in for the reader: page 1 has one doubtful amount."""
    def __init__(self, sure=0.7):
        self.sure = sure

    def read(self, im):
        lines = [[x] for x in LINES] + TABLE
        return [word(c, 10 + 300 * i, 10 + 60 * n, self.sure if c == "4,000.00" else 0.99) for n, r in enumerate(lines) for i, c in enumerate(r) if c], 0


@pytest.fixture
def case(database, tmp_path):
    paper(tmp_path)
    (tmp_path / "torn.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"SYNTHETIC")
    owner = db.one("INSERT INTO users (username, role, password_hash) VALUES (%s, 'IO', 'x') RETURNING id", tmp_path.name)["id"]
    return add_case(owner, tmp_path, "OCR")


def file(case, name="paper.png"):
    return db.one("SELECT * FROM source_files WHERE case_id = %s AND name = %s", case, name)


def finish(case):
    while intake.work_once() or db.one("SELECT 1 FROM source_files WHERE case_id = %s AND status IN ('queued', 'importing') LIMIT 1", case):
        time.sleep(0.01)


def test_doubtful_text_waits_for_the_officer(case, tmp_path):
    before = intake.sha256(tmp_path / "paper.png")
    assert file(case)["status"] == "needs OCR" and not db.one("SELECT 1 FROM ocr_pages WHERE case_id = %s", case)        # nothing is read unasked
    for name in ("paper.png", "torn.png"):
        ocr.read_file(file(case, name), Eyes())          # not through the queue: the app's own worker may be running
    assert file(case, "torn.png")["status"] == "needs OCR" and "could not be opened" in file(case, "torn.png")["reason"]
    f = file(case)
    assert f["status"] == "check" and f["record_type"] == "Bank Statement" and 90 < f["ocr"] < 99
    assert intake.choose(case, [{"id": f["id"], "record_type": "Bank Statement"}]) == []                                 # not usable before the check
    assert ocr.correct(f, 1, [{"row": 5, "cell": 9, "text": "x"}]) is None
    assert ocr.correct(f, 1, [{"row": 5, "cell": 2, "text": "4,100.00"}]) == "ready"
    cell = db.one("SELECT rows FROM ocr_pages WHERE file_id = %s", f["id"])["rows"][5][2]
    assert (cell["t"], cell["was"]) == ("4,100.00", "4,000.00")
    assert intake.choose(case, [{"id": f["id"], "record_type": "Bank Statement"}])
    finish(case)
    assert [int(r["debit"] or 0) for r in db.query("SELECT debit FROM transactions WHERE file_id = %s ORDER BY seq", f["id"])] == [0, 4100]
    assert graph.page_image(case, "paper.png", 1, rows={(1, 6)})[:4] == b"\x89PNG"
    # answers say that it is an extract, and a shared case takes the extract along
    marked = main._marked(case, [Source(case, "paper.png", 6, 1), Source(case, "other.csv", 1)])
    assert marked[0]["ocr"] == f["ocr"] and "ocr" not in marked[1]
    owner = db.one("SELECT owner FROM cases WHERE id = %s", case)["owner"]
    there = share.unpack(share.pack(case, owner, "a long test password"), "a long test password", owner)
    assert ocr.rows(file(there)) == ocr.rows(file(case))
    # a later correction reaches the records
    assert ocr.correct(file(case), 1, [{"row": 5, "cell": 2, "text": "4,000.00"}])
    finish(case)
    assert file(case)["status"] == "imported" and db.one("SELECT max(debit) AS m FROM transactions WHERE file_id = %s", f["id"])["m"] == 4000
    assert intake.sha256(tmp_path / "paper.png") == before


def test_clear_text_can_be_imported_at_once(case):
    ocr.read_file(file(case), Eyes(0.99))
    assert file(case)["status"] == "ready" and ocr.ask(case, file(case)["id"]) is None          # nothing left to read


def test_a_real_picture(tmp_path):
    paper(tmp_path)
    im = ocr.picture(tmp_path / "paper.png", "image", 1).rotate(180)
    words, turn = ocr.Reader().read(im)
    rows, _ = ocr.layout(words, im.size)
    got = parse.parse(tmp_path / "paper.png", "image", "Bank Statement", [(n, 1, [c["t"] for c in r]) for n, r in enumerate(rows, 1)])
    assert "ATM WDL" in [c["t"] for r in rows for c in r]
    assert turn == 180 and got.accounts[0]["number"] == "700000004499"
    assert [(str(r["debit"]), str(r["credit"]), str(r["balance"])) for r in got.rows] == [("None", "50000.00", "51000.00"), ("4000.00", "None", "47000.00")]
