"""The practice case must keep the totals the news reports gave, and what a careful officer would find in it."""
import pytest

from app import analysis, db
from app.ai.tools import REGISTRY
from sample import chennai_2024 as c
from tests.conftest import add_case


@pytest.fixture(scope="module")
def study(database, tmp_path_factory):
    analysis.connect()
    owner = db.one("INSERT INTO users (username, role, password_hash) VALUES ('study_io', 'IO', 'x') RETURNING id")["id"]
    folder = c.generate(tmp_path_factory.mktemp("study"))
    return add_case(owner, folder, c.CRIME_NO), folder


def test_the_money_adds_up_to_the_reported_totals(study):
    case, _folder = study
    total = lambda where: db.one(f"SELECT coalesce(sum(debit), 0) AS n FROM tx WHERE case_id = %s AND {where}", case)["n"]
    assert total(f"account = '{c.A_COMPLAINANT}'") == c.TOTAL == 46_700_000
    assert total("narration LIKE 'CASH WDL%%'") == c.CASH
    last = db.query("SELECT DISTINCT ON (account) account, balance FROM transactions WHERE case_id = %s ORDER BY account, id DESC", case)
    assert sum(r["balance"] for r in last if r["account"] != c.A_COMPLAINANT) == c.HELD
    assert db.one("SELECT min(balance) AS n FROM transactions WHERE case_id = %s", case)["n"] >= 0


def test_the_leads_are_found(study):
    case, _folder = study
    steps = REGISTRY["next_steps"].call(case).facts
    assert ("step_statement", c.FIRST["D"]) in {(f.label, f.about) for f in steps}          # not in the largest payment's trail
    assert {f.label for f in REGISTRY["connections"].call(case).facts} >= {"shared_handset"}
    near = [(frozenset(f.about.split(", ")[0].split(" – ")), f.about.split(", ")[1], f.value) for f in REGISTRY["calls_near_payments"].call(case, limit=30).facts]
    assert near and len(set(near)) == len(near)         # a call held in both phones' records is listed once for each payment


def test_every_record_says_it_is_made_up(study):
    _case, folder = study
    assert "NOT the police record" in (folder / "READ FIRST.txt").read_text(encoding="utf-8")
    for p in folder.rglob("*.csv"):
        text = p.read_text(encoding="utf-8")
        assert "MADE-UP" in text or "Made-up" in text, p.name
