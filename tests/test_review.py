"""One test for each problem the independent review found in reading, trailing and searching records."""
from datetime import date
from datetime import time as clock

import openpyxl
import pytest

from app import analysis, db, docs, graph, intake
from app.ai.answer import render
from app.ai.tools import Item, MissingArgument
from app.parse import Unreadable, _read_narration, detect, parse
from app.trail import Book, trail
from tests.conftest import add_case

HEAD = "Date,Time,Narration,Ref No,Debit,Credit,Balance\n"
A, B, C, D = "111111111111", "222222222222", "333333333333", "444444444444"


def bank(account: str, *rows: str, head: str = HEAD) -> str:
    return f"Account Number,{account}\n{head}" + "\n".join(rows) + "\n"


def read(tmp_path, text, kind="Bank Statement"):
    p = tmp_path / "x.csv"
    p.write_text(text, encoding="utf-8")
    return parse(p, "CSV", kind)


@pytest.fixture
def case(database, tmp_path):
    made = []

    def make(**files):
        owner = db.one("INSERT INTO users (username, role, password_hash) VALUES (%s, 'IO', 'x') RETURNING id", f"r{tmp_path.name}{len(made)}")["id"]
        folder = tmp_path / f"case{len(made)}"
        folder.mkdir()
        for name, text in files.items():
            (folder / f"{name}.csv").write_text(text, encoding="utf-8")
        made.append(add_case(owner, folder, "R/1"))
        return made[-1]
    return make


# ---------- reading files ----------

@pytest.mark.parametrize("text", [
    "NEFT/SBIN526317123456/RAMESH K/HDFC", "IMPS/P2A/631712345678/RAMESH/HDFC", "NEFT DR-HDFC0001234-RAMESH-N317261234567890",
    "NEFT*HDFC0000001*N317262123456789*RAMESH", "UPI/631712345678/631712345679/RAMESH", "PAYMENT TO 631712345678 VIA UPI"])
def test_a_bank_reference_is_never_an_account(text):
    assert _read_narration(text, "S98765432")["party_account"] is None or "TO 6317" in text
    assert _read_narration(text, "631712345678")["party_account"] is None


def test_an_account_after_an_account_word_is_kept():
    assert _read_narration("IMPS/611111111103/KUMAR/A/C 001234567890123", "")["party_account"] == "001234567890123"
    assert _read_narration("TRANSFER TO 4897695162091", "")["party_account"] == "4897695162091"
    assert _read_narration("NEFT A/C NO XXXX4471", "")["party_account"] == "XXXX4471"


@pytest.mark.parametrize("ref", ["N/A", "6.31712E+11", "-", "NIL", "000000000000", "12", "NOTAVAILABLE"])
def test_an_unusable_reference_is_empty_and_the_narration_is_used(ref):
    assert _read_narration("RENT", ref)["ref"] is None
    assert _read_narration("UPI/DR/631712345678/RAMESH", ref)["ref"] == "631712345678"


def test_debits_are_never_read_as_credits(tmp_path):
    for heading, out, into in (("Type", "D", "C"), ("Type", "W", "D"), ("Debit/Credit", "Debit", "Credit"), ("Dr/Cr", "Dr.", "Cr.")):
        got = read(tmp_path, bank(A, f"12/11/2026,X,5000,{out}", f"12/11/2026,Y,7000,{into}", head=f"Date,Narration,Amount,{heading}\n")).rows
        assert [(r["debit"], r["credit"]) for r in got] == [(5000, None), (None, 7000)], heading
    signed = read(tmp_path, bank(A, "12/11/2026,X,-5000", "12/11/2026,Y,7000", head="Date,Narration,Amount\n")).rows
    assert [(r["debit"], r["credit"]) for r in signed] == [(5000, None), (None, 7000)]


def test_an_amount_without_a_direction_is_rejected(tmp_path):
    got = read(tmp_path, bank(A, "12/11/2026,X,5000,UPI", "12/11/2026,Y,7000,", head="Date,Narration,Amount,Type\n"))
    assert got.rows == [] and all("in or out" in r["reason"] for r in got.rejected) and len(got.rejected) == 2


def test_every_recognised_sheet_is_read(tmp_path):
    book = openpyxl.Workbook()
    head = ["Date", "Narration", "Debit", "Credit", "Balance"]
    for name, rows in (("one", [["Account Number", A], head, ["12/11/2026", "X", 5, "", 95], ["12/11/2026", "Y", 5, "", 90]]),
                       ("two", [head, ["13/11/2026", "Z", 10, "", 80]]),
                       ("three", [["Account Number", B], head, ["13/11/2026", "Q", "", 10, 10]]),
                       ("other", [["a"], ["b"], ["c"], ["d"], ["e"], ["f"], ["g"]])):
        sheet = book.create_sheet(name)
        for r in rows:
            sheet.append(r)
    del book["Sheet"]
    path = tmp_path / "many.xlsx"
    book.save(path)
    assert detect(path, "XLSX/XLS") == "Bank Statement"
    got = parse(path, "XLSX/XLS", "Bank Statement")
    assert [(r["account"], r["narration"], r["page"], r["row_no"]) for r in got.rows] == [(A, "X", None, 3), (A, "Y", None, 4), (A, "Z", 2, 2), (B, "Q", 3, 3)]
    assert [a["number"] for a in got.accounts] == [A, A, B] and got.read == 4
    assert any("Sheet 4" in w for w in got.warnings)


def test_a_call_is_stored_with_the_other_number_not_the_target_itself(tmp_path):
    text = ("MSISDN,Calling No,Called No,Date,Time,Duration,Call Type\n5000000001,5000000009,5000000001,12/11/2026,10:00:00,20,\n"
            "5000000001,5000000001,5000000008,12/11/2026,11:00:00,20,\n5000000001,5000000007,5000000008,12/11/2026,11:00:00,20,\n")
    got = read(tmp_path, text, "CDR")
    assert [(r["subject"], r["other"], r["direction"]) for r in got.rows] == [("5000000001", "5000000009", "in"), ("5000000001", "5000000008", "out")]
    assert len(got.rejected) == 1


def test_a_call_without_a_time_is_not_stored_as_midnight(tmp_path):
    got = read(tmp_path, "Calling No,Called No,Call Date Time,Duration\n5000000001,5000000009,12/11/2026,20\n", "CDR")
    assert got.rows == [] and len(got.rejected) == 1


def test_an_impossible_ip_address_is_not_stored(tmp_path):
    got = read(tmp_path, "MSISDN,Public IP,Session Start\n5000000001,999.1.1.1,12/11/2026 10:00:00\n5000000001,192.0.2.1,12/11/2026 10:00:00\n", "IPDR")
    assert [r["public_ip"] for r in got.rows] == ["192.0.2.1"] and len(got.rejected) == 1


# ---------- importing ----------

def test_one_bad_file_does_not_block_the_folder(case):
    c = case(bad='notes\n"unclosed ' + "word, and more\n" * 12000, good=bank(A, "12/11/2026,10:00:00,X,,5,,95"))
    assert {f["name"]: f["status"] for f in db.query("SELECT name, status FROM source_files WHERE case_id = %s", c)} == {"bad.csv": "ready", "good.csv": "imported"}


def test_a_failed_second_import_keeps_and_labels_the_first(case):
    c = case(good=bank(A, "12/11/2026,10:00:00,X,,5,,95"))
    f = db.one("SELECT * FROM source_files WHERE case_id = %s", c)
    intake.choose(c, [{"id": f["id"], "record_type": "CDR"}])
    while intake.work_once():
        pass
    f = db.one("SELECT * FROM source_files WHERE case_id = %s", c)
    assert (f["status"], f["record_type"], f["rows_read"]) == ("imported", "Bank Statement", 1) and "earlier records" in f["reason"]
    assert db.one("SELECT count(*) AS n FROM tx WHERE case_id = %s", c)["n"] == 1


def test_a_second_copy_of_the_app_is_refused(database):
    with pytest.raises(db.AlreadyOpen):
        db.lock(db.DATA)


# ---------- duplicates ----------

def test_repeats_inside_one_file_count_and_copies_across_files_do_not(case):
    rows = ["12/11/2026,,ATM,,500,,", "12/11/2026,,ATM,,500,,", "13/11/2026,,ATM,,500,,"]
    calls = "Calling No,Called No,Date,Time,Duration\n" + "5000000001,5000000009,12/11/2026,10:00:00,0\n" * 2
    c = case(a=bank(A, *rows), b=bank(A, *rows, "14/11/2026,,ATM,,500,,"), c=calls, d=calls + "5000000001,5000000009,13/11/2026,10:00:00,0\n")
    assert db.one("SELECT count(*) AS n FROM tx WHERE case_id = %s", c)["n"] == 4
    assert db.one("SELECT count(*) AS n FROM call WHERE case_id = %s", c)["n"] == 3


# ---------- the trail ----------

def test_the_same_reference_months_apart_is_not_a_match(case):
    c = case(a=bank(A, "12/01/2026,10:00:00,PAY,REF12345,500,,0"), b=bank(B, "12/11/2026,10:00:00,GET,REF12345,,500,500"))
    book = Book(c)
    assert not book.explained and book.match(next(t for t in book.rows.values() if t["debit"]))[0]["match"] == "unknown"


@pytest.fixture
def guess(case):
    """A pays someone, perhaps B. B then certainly pays C, who still holds the money."""
    return case(a=bank(A, "12/11/2026,10:00:00,PAY,,5000,,0"), b=bank(B, "12/11/2026,10:05:00,GET,,,5000,5000", "12/11/2026,10:10:00,PAY,REF12345,5000,,0"),
                c=bank(C, "12/11/2026,10:10:00,GET,REF12345,,5000,9000"))


def test_what_is_reached_only_through_a_guess_stays_a_guess(guess):
    book = Book(guess)
    t = trail(guess, next(x["id"] for x in book.rows.values() if x["account"] == A), book)
    assert [(e["match"], e["possible"]) for e in t["edges"]] == [("possible", True), ("matched", True)]
    assert {a["number"]: a["possible"] for a in t["act_first"]} == {B: True, C: True}
    certain = trail(guess, next(x["id"] for x in book.rows.values() if x["account"] == B and x["debit"]), book)
    assert [a["possible"] for a in certain["act_first"]] == [False]


def test_guesses_are_worded_as_guesses_everywhere(guess):
    labels = [f.label for f in analysis.money_trail(guess, subject=Item("A", A)).facts]
    assert "payment" not in labels and "last_balance" not in labels and "last_balance_possible" in labels
    labels = [f.label for f in analysis.case_summary(guess).facts]
    assert "payment_possible" in labels and "payment" not in labels and "last_balance" not in labels
    user = {"full_name": "T", "username": "t", "id": 1}
    row = db.one("SELECT * FROM cases WHERE id = %s", guess)
    text = docs._case_values(row, user, __import__("datetime").datetime.now(), "en", {"money_trail"}, None)["money_trail"]
    assert all("verify" in line for line in text.splitlines())


def test_a_trail_says_which_payment_it_follows_and_what_it_leaves_out(case):
    c = case(a=bank(A, *(f"12/11/2026,10:{i:02}:00,ATM WDL,,{100 + i},,{9000 - i}" for i in range(30)), "12/11/2026,09:00:00,GET,,,90000,90000"))
    got = {f.label: f for f in analysis.money_trail(c, subject=Item("A", A)).facts}
    assert got["trail_start"].value == "₹90,000" and got["more_steps"].value == "10"
    two = case(a=bank(A, "12/11/2026,10:00:00,PAY ONE,,5000,,5000", "13/11/2026,10:00:00,PAY TWO,,5000,,0"))
    facts = analysis.money_trail(two, subject=Item("M", "5000")).facts
    assert facts[0].label == "trail_start" and {f.label: f.value for f in facts}["trail_others"] == "1"


# ---------- searches ----------

@pytest.fixture
def money(case):
    return case(a=bank(A, "12/11/2026,10:00:00,P1,,150000,,1", "12/11/2026,23:30:00,P2,,250000,,1", "12/11/2026,11:00:00,P3,,500,,1"), b=bank(B, "12/11/2026,12:00:00,Q,,300000,,1"))


@pytest.mark.parametrize("subject,other,hours,found", [
    (Item("M", "≥200000"), Item("A", A), None, ["₹2,50,000"]), (Item("A", A), Item("M", "≥200000"), None, ["₹2,50,000"]),
    (Item("M", "≥100000"), Item("M", "≤200000"), None, ["₹1,50,000"]), (Item("M", "500"), Item("M", "300000"), None, ["₹500", "₹3,00,000"]),
    (Item("A", A), None, (23, 4), ["₹2,50,000"])])
def test_every_limit_in_a_payment_search_is_applied(money, subject, other, hours, found):
    got = analysis.find_transactions(money, subject=subject, other=other, hours=hours)
    assert [f.value for f in got.facts] == found and got.hours == hours


def test_payments_without_a_time_are_not_dropped_silently(case):
    c = case(a=bank(A, "12/11/2026,,P1,,150000,,1", "12/11/2026,,P2,,250000,,1"))
    assert {f.label: f.value for f in analysis.find_transactions(c, subject=Item("A", A), hours=(2, 4)).facts} == {"no_time": "2"}


def test_a_trail_from_one_account_and_amount(money):
    facts = analysis.money_trail(money, subject=Item("M", "250000"), other=Item("A", A)).facts
    assert facts[0].value == "₹2,50,000" and A in facts[0].about
    assert analysis.money_trail(money, subject=Item("M", "250000"), other=Item("A", B)).facts == []


def test_all_internet_sessions_are_counted(case):
    rows = "".join(f"5000000001,192.0.2.1,12/11/2026 10:{i // 60:02}:{i % 60:02}\n" for i in range(250))
    c = case(a="MSISDN,Public IP,Session Start\n" + rows)
    assert next(f.value for f in analysis.number_profile(c, subject=Item("P", "5000000001")).facts if f.label == "ip_session") == "250"


# ---------- documents ----------

def test_a_field_the_officer_cleared_stays_empty(money):
    row, user = db.one("SELECT * FROM cases WHERE id = %s", money), {"full_name": "T", "username": "t", "id": 1}
    template = {"filename": "x.txt", "content": "{{station}} {{district}}".encode(), "lang": "en"}
    assert docs.prepare(row, user, template, {"station": " "}) == {"station": "", "district": "Chennai"}


# ---------- gaps found on a second reading of the requirements ----------

MULE = bank(B, "05/11/2026,11:00:00,UPI/IN,222222222221,,80000,80500", "05/11/2026,11:06:00,UPI/OUT,333333333331,79500,,1000", "09/11/2026,10:00:00,UPI/IN,222222222223,,900,1900")


def test_money_that_came_and_left_quickly_is_found_outside_the_followed_trail(case):
    c = case(a=bank(A, "01/11/2026,10:00:00,UPI/BIG,111111111112,900000,,1"), b=MULE, d=bank(D, "05/11/2026,,UPI/IN,444444444441,,500,500"))
    r = analysis.find_transactions(c, rapid_only=True)
    assert [(f.label, f.value) for f in r.facts] == [("rapid_in", "₹80,000"), ("rapid_out", "₹79,500"), ("no_time", "1")]
    assert B in r.facts[0].about and r.facts[1].about == "6" and [s.row for s in r.facts[1].sources]
    text = render(r, "en").text
    assert "ndicator to verify" in text and "80%" in text and "60 minutes" in text and "80%" in render(r, "ta").text
    assert analysis.find_transactions(c, subject=Item("A", A), rapid_only=True).facts == []
    assert ("rapid", B) in [(f.label, f.value) for f in analysis.case_summary(c).facts]


def test_the_first_and_last_call_of_every_day_are_given(case):
    rows = "".join(f"5000000001,5000000002,{d:02}/11/2026,{h}:00:00,60,OUT\n" for d in range(1, 26) for h in ("09", "13", "18"))
    c = case(a="Calling No,Called No,Date,Time,Duration,Call Type\n" + rows)
    days = [(f.about, f.value) for f in analysis.call_activity(c, subject=Item("P", "5000000001")).facts if f.label == "day_calls"]
    assert len(days) == 25 and days[0] == ("1 Nov 2026", "09:00 – 18:00") and days[-1][0] == "25 Nov 2026"


def test_calls_that_cannot_be_compared_with_payments_are_not_called_absent(case):
    c = case(a=bank(A, "05/11/2026,,UPI/OUT,444444444444,79500,,1"), b="Calling No,Called No,Date,Time,Duration,Call Type\n5000000001,5000000002,05/11/2026,11:00:00,60,OUT\n5000000001,5000000003,05/11/2026,12:00:00,60,OUT\n")
    r = analysis.calls_near_payments(c)
    assert [(f.label, f.value) for f in r.facts] == [("no_time", "1")]
    assert "could not be checked" in render(r, "en").text and "Calls close in time" not in render(r, "en").text


def test_the_summary_covers_every_kind_of_record(cases):
    analysis.connect()
    r = analysis.case_summary(cases["one"])
    labels = {f.label for f in r.facts}
    assert {"call_total", "holder", "ip_session", "statement", "payment", "last_balance", "rapid", "forwarded", "shared_handset", "also_in_case"} <= labels
    assert len({(f.label, f.value, f.about) for f in r.facts}) == len(r.facts) and sum(f.label == "payment" for f in r.facts) > 1
    text = render(r, "en").text
    assert [x for x in text.splitlines() if x.endswith(":")][1:] == ["Calls:", "People and phones:", "Internet use:", "Money:", "Other cases:", "Indicators to verify:"]
    assert text.count("•") == len(r.facts)


def test_a_payee_and_an_address_in_two_cases_are_linked(database, tmp_path):
    owner = db.one("INSERT INTO users (username, role, password_hash) VALUES ('payees', 'IO', 'x') RETURNING id")["id"]
    ids = []
    for n, (acc, ip) in enumerate(((A, "10.0.0.5"), (B, "10.0.0.5"))):
        folder = tmp_path / str(n)
        folder.mkdir()
        (folder / "s.csv").write_text(bank(acc, f"01/11/2026,10:00:00,UPI/{'Payee  Samename' if n else 'PAYEE SAMENAME'}/x@okbank,5555555555{n}1,900,,100", f"02/11/2026,10:00:00,ATM WDL CHENNAI,5555555555{n}2,900,,100"), encoding="utf-8")
        (folder / "i.csv").write_text(f"MSISDN,Source IP,Destination IP,Session Start,IMEI\n500000000{n},{ip},198.51.100.{n + 1},12/11/2026 10:00:00,350000000000017\n500000000{n},203.0.113.9,,12/11/2026 11:00:00,\n", encoding="utf-8")
        ids.append(add_case(owner, folder, f"P/{n}"))
    analysis.connect()
    assert [(m["kind"], m["value"], m["verify"]) for m in graph.matches(ids[0])] == [("imei", "35000000000001", False), ("ip", "203.0.113.9", True), ("name", "PAYEE SAMENAME", True)]
    said = analysis.connections(ids[0], subject=Item("H", "Payee Samename")).facts
    assert [(f.label, f.value) for f in said] == [("maybe_in_case", "P/1")] and {s.case_id for s in said[0].sources} == set(ids)


@pytest.mark.parametrize("text", ["UPI/OUT/333333333333", "UPI/PAID/333333333333", "IMPS/SENT/333333333333", "UPI/PAYMENT RECEIVED/333333333333"])
def test_a_word_about_the_payment_is_not_a_payee(text):
    assert _read_narration(text, "")["party"] is None
