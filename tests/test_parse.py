import hashlib
import time
from datetime import date
from datetime import time as clock
from decimal import Decimal

import psycopg
import pytest

from app import db, intake
from app.parse import _read_narration, detect, file_kind, imei, money, parse, phone, when
from sample.generate import A_1188, S1, S2, big_cdr


@pytest.mark.parametrize("raw,value", [
    ("+91 50000 00001", (S1, "phone")), ("0091" + S1, (S1, "phone")), ("0" + S1, (S1, "phone")), ("91" + S1, (S1, "phone")),
    ("AD-HDFCBK", ("AD-HDFCBK", "service")), ("121", ("121", "service")), ("5.00000E+09", (None, "phone")), ("", (None, "phone"))])
def test_phone(raw, value):
    assert phone(raw) == value


def test_imei():
    assert imei("350000000000017") == ("350000000000017", False)
    assert imei("3.5E+14") == (None, True)
    assert imei("000000000000000") == (None, False)


@pytest.mark.parametrize("raw,value", [
    ("12/11/2026 14:02:10", (date(2026, 11, 12), clock(14, 2, 10))), ("12-Nov-2026 2:05 PM", (date(2026, 11, 12), clock(14, 5))),
    ("12/11/26", (date(2026, 11, 12), None)), ("2026-11-12", (date(2026, 11, 12), None)), ("31/02/2026", (None, None)), ("total", (None, None))])
def test_when(raw, value):
    assert when(raw) == value


@pytest.mark.parametrize("raw,value", [("4,80,000.00", "480000"), ("₹5,000 Cr", "5000"), ("(250.50)", "-250.50"), ("", None), ("abc", None)])
def test_money(raw, value):
    assert money(raw) == (None if value is None else Decimal(value))


def test_every_file_is_listed_with_type_and_status(cases):
    got = {f["name"]: (f["record_type"], f["status"]) for f in db.query("SELECT * FROM source_files WHERE case_id = %s", cases["one"])}
    assert got == {
        "CDR_5000000001.csv": ("CDR", "imported"), "CDR_5000000002.xlsx": ("CDR", "imported"), "IPDR_5000000001.csv": ("IPDR", "imported"),
        "CAF_table.csv": ("CAF", "imported"), "CAF_5000000002.pdf": ("CAF", "imported"),
        **{n: ("Bank Statement", "imported") for n in ("victim.csv", "4471.csv", "9023.xlsx", "1188.csv", "0061.csv", "0062.pdf")},
        "scan.png": ("Other", "needs OCR"), "broken.xlsx": ("Other", "ready"), "notes.xyz": ("Other", "unsupported")}


def test_calls_are_stored_from_the_subjects_side(cases):
    n = db.one("SELECT count(*) AS n, count(DISTINCT subject) AS s FROM calls WHERE case_id = %s", cases["one"])
    assert n == {"n": 88 + 13, "s": 2}
    r = db.one("SELECT * FROM calls WHERE case_id = %s AND subject = %s AND other = 'AD-HDFCBK' LIMIT 1", cases["one"], S1)
    assert (r["direction"], r["other_kind"]) == ("in", "service")
    assert db.one("SELECT forwarded_to FROM calls WHERE direction = 'forward'")["forwarded_to"] == "5000000099"
    r = db.one("SELECT * FROM calls WHERE case_id = %s AND subject = %s AND other = '5000000020' AND direction = 'in' LIMIT 1", cases["one"], S2)
    assert r["imei"] == "350000000000010"


def test_rejected_rows_and_warnings_are_kept(cases):
    f = db.one("SELECT * FROM source_files WHERE name = 'CDR_5000000001.csv'")
    assert f["rows_read"] == 89 and f["rows_rejected"] == 1 and "damaged by Excel" in f["warnings"][0]
    r = db.one("SELECT * FROM rejected_rows WHERE file_id = %s", f["id"])
    assert "date" in r["reason"] and "not a date" in r["raw"]


def test_bank_layouts(cases):
    rows = db.query("SELECT * FROM transactions WHERE account = %s ORDER BY seq", A_1188)
    assert [r["narration"][:8] for r in rows] == ["INTEREST", "IMPS/611", "ATM WDL ", "TRANSFER", "IMPS/611"]
    assert rows[1]["credit"] == 200000 and rows[1]["time"] is None and rows[1]["ref"] == "611111111103"
    r = db.one("SELECT * FROM transactions WHERE account = '300000009023' AND debit IS NOT NULL")
    assert (r["debit"], r["mode"], r["party_account"], r["party"]) == (245000, "NEFT", "400000007750", "SURESH TEST")
    r = db.query("SELECT * FROM transactions WHERE account = '600000000062' ORDER BY seq")
    assert len(r) == 2 and r[0]["page"] == 1
    a = db.one("SELECT * FROM accounts WHERE number = '200000004471'")
    assert (a["holder"], a["phone"], a["bank"]) == ("Murugan S", S1, "SYNTHETIC BANK OF TESTING")


def test_subscribers_and_sessions(cases):
    a, b = db.query("SELECT * FROM subscribers WHERE case_id = %s ORDER BY phone", cases["one"])
    assert (a["name"], a["relative"], a["address"], a["iccid"]) == ("Murugan S", "Selvam Test", "1 Synthetic Street, Chennai", "8991000000000000001")
    assert (b["phone"], b["name"], b["id_type"], b["activated"], b["circle"], b["page"]) == (S2, "Ravi Test", "Driving Licence", "05/06/2026", "Tamil Nadu", 1)
    s = db.query("SELECT * FROM ip_sessions WHERE case_id = %s ORDER BY started", cases["one"])
    assert (s[0]["public_ip"], s[0]["public_port"], s[0]["bytes"]) == ("192.0.2.15", 40001, 150000)


def test_raw_row_matches_the_file(cases, folders):
    r = db.one("SELECT c.*, f.path FROM calls c JOIN source_files f ON f.id = file_id WHERE direction = 'forward'")
    line = (folders["one"] / r["path"]).read_text(encoding="utf-8").splitlines()[r["row_no"] - 1]
    assert line.replace(",", " | ").startswith(r["raw"][:60].split(" | SYN")[0])


def test_evidence_is_untouched_and_rescan_sees_changes(database, tmp_path, cases):
    folder = tmp_path / "e"
    folder.mkdir()
    file = folder / "x.csv"
    file.write_text("Calling No,Called No,Call Date,Call Time\n5000000001,5000000002,01/01/2026,10:00\n")
    before = hashlib.sha256(file.read_bytes()).hexdigest(), file.stat().st_mtime_ns
    from tests.conftest import add_case
    case = add_case(cases["owner"], folder, "9/2026")
    assert (hashlib.sha256(file.read_bytes()).hexdigest(), file.stat().st_mtime_ns) == before
    (folder / "copy.csv").write_bytes(file.read_bytes())
    file.write_text(file.read_text() + "\n")
    intake.scan(case)
    got = {f["name"]: f for f in db.query("SELECT * FROM source_files WHERE case_id = %s", case)}
    assert got["x.csv"]["changed"] and got["x.csv"]["sha256"] == before[0] and got["copy.csv"]["status"] == "duplicate"


def test_wrong_type_fails_with_a_reason_and_can_be_corrected(database, folders):
    p = folders["one"] / "CAF_table.csv"
    assert detect(p, file_kind(p)[0]) == "CAF"
    with pytest.raises(Exception, match="No CDR heading"):
        parse(p, "CSV", "CDR")


def test_interrupted_import_resumes(cases):
    db.run("UPDATE source_files SET status = 'importing' WHERE name = 'CDR_5000000002.xlsx'")
    db.run("UPDATE source_files SET status = 'queued' WHERE status = 'importing'")
    assert intake.work_once()
    assert db.one("SELECT count(*) AS n FROM calls WHERE subject = %s", S2)["n"] == 13


def test_audit_log_cannot_be_changed(database):
    db.audit("someone", "test")
    for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(psycopg.Error):
            db.run(sql)


def test_large_call_record_is_fast(cases, tmp_path):
    folder = tmp_path / "big"
    folder.mkdir()
    big_cdr(folder / "big.csv")
    from tests.conftest import add_case
    start = time.perf_counter()
    case = add_case(cases["owner"], folder, "10/2026")
    took = time.perf_counter() - start
    assert db.one("SELECT count(*) AS n FROM calls WHERE case_id = %s", case)["n"] == 100_000
    assert took < 60, took
    db.run("DELETE FROM calls WHERE case_id = %s", case)


@pytest.mark.parametrize("text, party", [("SALARY CREDIT", None), ("OPENING TRANSFER OWN ACCOUNT", None), ("P2P USDT PURCHASE CRYPTO EXCHANGE", None),
                                         ("IMPS/611111111101/TEST VICTIM", "TEST VICTIM"), ("UPI/611111111102/RAVI TEST/A/C 300000009023", "RAVI TEST")])
def test_a_description_is_not_kept_as_a_name(text, party):
    assert _read_narration(text, "")["party"] == party
