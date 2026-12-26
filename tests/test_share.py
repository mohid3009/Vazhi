"""A case sent from one officer's copy of the app to another's, locked with a password."""
import io
import zipfile
from pathlib import Path

import pytest

from app import db, share

PASSWORD = "shared-only-password"
TABLES = ("source_files", "calls", "accounts", "transactions", "ip_sessions", "subscribers", "rejected_rows")


def count(table, case):
    return db.one(f"SELECT count(*) AS n FROM {table} WHERE case_id = %s", case)["n"]


@pytest.fixture(scope="module")
def sent(cases):
    other = db.one("INSERT INTO users (username, role, password_hash) VALUES ('receiver', 'IO', 'x') RETURNING id")["id"]
    db.run("INSERT INTO messages (case_id, user_id, role, text, sources) VALUES (%s, %s, 'assistant', 'note', %s)",
           cases["one"], cases["owner"], f'[{{"case_id": {cases["one"]}, "file": "a.csv", "row_no": 2, "page": null}}]')
    return {**cases, "other": other, "file": share.pack(cases["one"], cases["owner"], PASSWORD)}


def test_nothing_is_readable_without_the_password(sent):
    assert not any(x in sent["file"] for x in (b"Synthetic", b"101/2026", b"5000000001", b"victim", b"PK\x03\x04"))
    with pytest.raises(share.BadPackage):
        share.unpack(sent["file"], "not the password", sent["other"])
    with pytest.raises(share.BadPackage):
        share.unpack(sent["file"][:-1] + bytes([sent["file"][-1] ^ 1]), PASSWORD, sent["other"])
    with pytest.raises(share.BadPackage):
        share.unpack(b"something else entirely", PASSWORD, sent["other"])
    assert not db.one("SELECT 1 FROM cases WHERE owner = %s", sent["other"])          # a refused file leaves nothing behind


def test_the_whole_case_arrives(sent):
    new = share.unpack(sent["file"], PASSWORD, sent["other"])
    old = sent["one"]
    assert new != old
    for t in (*TABLES, "messages"):
        assert count(t, new) == count(t, old), t
    case = db.one("SELECT * FROM cases WHERE id = %s", new)
    assert case["owner"] == sent["other"] and case["crime_no"] == "101/2026"
    theirs = db.one("SELECT folder FROM cases WHERE id = %s", old)["folder"]
    for f in db.query("SELECT path, sha256 FROM source_files WHERE case_id = %s", new):
        assert (Path(case["folder"]) / f["path"]).read_bytes() == (Path(theirs) / f["path"]).read_bytes()
    assert db.one("SELECT sources FROM messages WHERE case_id = %s", new)["sources"][0]["case_id"] == new
    # every record still points at a file of its own case
    for t in TABLES[1:]:
        assert not db.one(f"SELECT 1 FROM {t} r JOIN source_files f ON f.id = r.file_id WHERE r.case_id = %s AND f.case_id <> r.case_id", new), t


def test_the_copied_evidence_can_be_scanned_again(sent):
    from app import intake
    new = share.unpack(sent["file"], PASSWORD, sent["other"])
    before = count("source_files", new)
    intake.scan(new)
    assert count("source_files", new) == before and not db.one("SELECT 1 FROM source_files WHERE case_id = %s AND changed", new)


def test_a_file_cannot_be_written_outside_the_case(sent):
    plain = io.BytesIO()
    with zipfile.ZipFile(plain, "w") as z:
        z.writestr("case.json", '{"case": {"crime_no": "1", "incident_date": "2026-01-01", "station": "s", "district": "d"}, "tables": {"source_files": [{"id": 1, "path": "../../escaped.txt"}]}}')
        z.writestr("evidence/../../escaped.txt", "x")
    with pytest.raises(share.BadPackage):
        share.unpack(share.seal(plain.getvalue(), PASSWORD), PASSWORD, sent["other"])
    assert not list(db.DATA.parent.rglob("escaped.txt"))


def test_every_value_arrives_unchanged(sent):
    new = share.unpack(sent["file"], PASSWORD, sent["other"])
    ours = {"id", "case_id", "file_id"}         # numbered afresh on each computer
    for t in TABLES:
        a, b = ([{k: v for k, v in r.items() if k not in ours} for r in db.query(f"SELECT * FROM {t} WHERE case_id = %s ORDER BY id", c)] for c in (sent["one"], new))
        assert a == b, t
