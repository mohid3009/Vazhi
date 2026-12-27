"""The sample cases have known answers. These are they."""
import re
from datetime import date

import pytest

from app import analysis, db, graph
from app.ai.answer import render
from app.ai.tools import REGISTRY, Item, MissingArgument
from app.trail import Book, trail
from sample.generate import A_1188, A_4471, A_7750, A_9023, A_VICTIM, A_X, A_Y, HELPER, S1, S2, S3, VICTIM


@pytest.fixture(scope="module")
def one(cases):
    return cases["one"]


@pytest.fixture(scope="module")
def money(one):
    return trail(one, Book(one).roots()[0]["id"])


def _edges(t):
    name = {n["id"]: n["number"] or n["kind"] for n in t["nodes"]}
    return sorted((name[e["source"]], name[e["target"]], int(e["amount"]), e["match"], e["mixed"]) for e in t["edges"])


def test_money_trail_is_exactly_the_known_answer(money):
    assert _edges(money) == sorted([
        (A_VICTIM, A_4471, 480000, "matched", False),
        (A_4471, A_9023, 250000, "matched", True), (A_4471, A_1188, 200000, "matched", True),
        (A_4471, A_1188, 10000, "missing", True),                       # not in the receiving statement
        (A_9023, A_7750, 245000, "named", True),                        # no statement held
        (A_1188, "ATM", 100000, "ends", True),
        (A_1188, A_X, 50000, "possible", True), (A_1188, A_Y, 50000, "possible", True),     # both shown, neither chosen
        (A_1188, A_4471, 20000, "matched", True),                       # money comes back
        (A_Y, "ATM", 4000, "ends", False)])
    column = {n["number"]: n["column"] for n in money["nodes"] if n["number"]}
    assert column == {A_VICTIM: 0, A_4471: 1, A_9023: 2, A_1188: 2, A_7750: 3, A_X: 3, A_Y: 3}


def test_every_arrow_has_proof(money):
    assert all(e["proof"] and all(p["raw"] and p["file"] for p in e["proof"]) for e in money["edges"])
    assert all(len(e["proof"]) == 2 for e in money["edges"] if e["match"] in ("matched", "possible"))


def test_accounts_to_act_on_first(money):
    assert [(a["number"], int(a["balance"]), a["possible"]) for a in money["act_first"]] == [
        (A_X, 50000, True), (A_Y, 46000, True), (A_4471, 45000, False), (A_1188, 31000, False), (A_9023, 7000, False)]
    assert [(a["number"], int(a["received"])) for a in money["no_statement"]] == [(A_7750, 245000)]


def test_rapid_movement_is_an_indicator_only_when_times_are_known(money):
    rapid = {n["number"] for n in money["nodes"] if n["rapid"]}
    assert rapid == {A_4471, A_9023}


def test_trail_can_start_from_a_credit(one):
    credit = db.one("SELECT id FROM tx WHERE account = %s AND credit = 250000", A_9023)["id"]
    assert _edges(trail(one, credit)) == [(A_9023, A_7750, 245000, "named", True)]


def test_graph_shares_a_handset_and_a_case(one, cases):
    g = graph.graph(one)
    links = {x["id"]: x for x in g["links"]}
    imei = "imei:35000000000001"
    assert {f"handset|{imei}|phone:{S1}", f"handset|{imei}|phone:{S2}"} <= links.keys()
    assert f"called|phone:{S1}|phone:{S2}" not in links
    assert links[f"registered|account:{A_4471}|phone:{S1}"]
    assert [x for x in links if x.startswith("case|")] == [f"case|case:{cases['two']}|phone:{S3}"]
    nodes = {n["id"]: n for n in g["nodes"]}
    assert nodes[f"phone:{S1}"]["held"] and not nodes[f"phone:{HELPER}"]["held"] and nodes["phone:AD-HDFCBK"]["service"]
    assert nodes[f"phone:{S1}"]["name"] == "Murugan S"


def test_every_link_has_proof(one):
    assert all(graph.proof(one, x["id"], limit=1) for x in graph.graph(one)["links"])


def test_path_uses_the_handset_not_the_service_sender(one):
    steps = graph.path(one, f"phone:{S2}", f"account:{A_4471}")
    assert [s["kind"] for s in steps] == ["called", "called", "registered"] or [s["kind"] for s in steps] == ["handset", "handset", "registered"]
    assert not any("AD-HDFCBK" in s["id"] for s in steps)
    assert graph.path(one, f"phone:{S2}", "phone:5999999999") is None


def test_other_officers_cases_are_never_linked(one, folders):
    from tests.conftest import add_case
    stranger = db.one("INSERT INTO users (username, role, password_hash) VALUES ('stranger', 'IO', 'x') RETURNING id")["id"]
    theirs = add_case(stranger, folders["two"], "SECRET/2026")
    assert theirs not in graph.other_cases(one)
    assert "SECRET" not in str(graph.graph(one)) + str(graph.matches(one)) + str(graph.profile(one, "phone", S3))
    with pytest.raises(ValueError):
        graph.proof(one, f"case|case:{theirs}|phone:{S3}")


def test_matches_cite_both_cases(one, cases):
    m, = [m for m in graph.matches(one) if m["kind"] == "phone"]
    assert (m["value"], m["case_id"], m["verify"]) == (S3, cases["two"], False)
    assert m["here"][0]["case_id"] == one and m["there"][0]["case_id"] == cases["two"]


# ---------- the assistant's tools ----------

def P(n):
    return Item("P", n)


def facts(name, case, **kw):
    analysis.connect()
    return [(f.label, f.value, f.about) for f in REGISTRY[name].call(case, **kw).facts]


def test_number_profile(one):
    got = facts("number_profile", one, subject=P(S1))
    assert ("holder", "Murugan S", S1) in got and ("call_total", "88", S1) in got and ("registered_account", A_4471, S1) in got
    assert ("handset", "35000000000001", S1) in got and ("ip_session", "2", "192.0.2.15") in got
    assert facts("number_profile", one, subject=Item("H", "murugan s")) == got
    assert facts("number_profile", one, subject=P("5999999999")) == []


def test_top_contacts(one):
    got = facts("top_contacts", one, subject=P(S1), limit=3)
    assert got[0] == ("calls_with", "30", HELPER) and all("AD-" not in a for _, _, a in got)
    assert facts("top_contacts", one, subject=P(HELPER))[0] == ("calls_with", "30", S1)         # no call record held for this number
    assert facts("top_contacts", one, subject=P(S1), period=(date(2025, 1, 1), date(2025, 1, 2))) == []


def test_calls_at_night(one):
    assert facts("top_contacts", one, subject=P(S1), hours=(2, 4))[0] == ("calls_with", "5", S3)
    assert facts("call_activity", one, subject=P(S1), hours=(22, 2)) == []
    r = REGISTRY["top_contacts"].call(one, subject=P(S1), hours=(2, 4))
    assert "Hours: 2:00 to 4:00" in render(r, "en").text


def test_call_activity_and_between(one):
    got = facts("call_activity", one, subject=P(S1), limit=1)
    assert got[1][0] == "busiest_day" and got[1][2] == "12 Nov 2026" and ("day_calls", "09:00 – 18:00", "12 Nov 2026") in got
    assert facts("calls_between", one, subject=P(S1), other=P(S2)) == []
    assert facts("calls_between", one, subject=P(HELPER), other=P(S1))[0] == ("calls_with", "30", S1)


def test_patterns(one):
    got = facts("call_patterns", one)
    assert ("forwarded", "5000000099", S1) in got and ("night_calls", "5", S1) in got
    assert any(label == "call_spike" and "12 Nov 2026" in about for label, _, about in got)


def test_calls_near_payments(one):
    got = facts("calls_near_payments", one, limit=3)
    assert ("call_before", "₹4,80,000, 12 Nov 2026 14:02", f"{S1} – {HELPER}, 13:58") in got


def test_money_tools(one):
    got = facts("money_trail", one)
    assert got[0][0] == "trail_start" and got[1] == ("payment", "₹4,80,000", A_4471) and ("payment_missing", "₹10,000", A_1188) in got
    assert ("last_balance", "₹45,000 (12 Nov 2026 15:30)", A_4471) in got
    assert facts("money_trail", one, subject=Item("M", "245000"))[1] == ("payment", "₹2,45,000", A_7750)
    got = facts("find_transactions", one, subject=Item("A", A_9023))
    assert ("tx_in", "₹2,50,000", f"{A_9023}, 12 Nov 2026 14:09") in got
    assert len(facts("find_transactions", one, subject=Item("H", "Suresh Test"))) == 1


def test_connections(one, cases):
    got = facts("connections", one)
    assert ("shared_handset", S2, S1) in got or ("shared_handset", S1, S2) in got
    assert ("also_in_case", "102/2026", S3) in got
    assert facts("connections", one, subject=P(S2), other=Item("A", A_4471))


def test_next_steps_give_reason_and_record(one):
    got = facts("next_steps", one)
    assert ("step_call_records", str(30 + 4 + 4), HELPER) in got and ("step_statement", "₹2,45,000", A_7750) in got
    assert ("step_missing", "₹10,000", A_1188) in got and ("step_verify", "₹50,000", A_X) in got


def test_ip_and_summary(one):
    assert ("ip_session", "2", "192.0.2.15") in facts("ip_sessions", one, subject=Item("N", "192.0.2.15"))
    got = facts("case_summary", one)
    assert ("payment", "₹4,80,000", A_4471) in got and len(got) <= 40
    assert facts("clarify", one) == []


def test_each_law_suggestion_names_a_fact_of_this_case(one):
    for lang in ("en", "ta"):
        got = REGISTRY["legal"].call(one, lang=lang).facts
        assert len(got) >= 6 and all(f.sources for f in got)
        if lang == "ta":        # only account names and numbers may be in English letters
            assert not re.search("[A-Za-z]{4,}", render(REGISTRY["legal"].call(one, lang=lang), lang).text)
    text = render(REGISTRY["legal"].call(one, lang="en"), "en").text
    assert "BNS 318: Cheating. May apply if" in text and "₹4,80,000" in text and "IPC" not in text


def test_preview_opens_the_document_at_the_item(one):
    p = graph.preview(one, "phone", S1)
    assert not p["changed"] and p["total"] and p["files"][0]["file"] == p["file"]
    for f in p["files"]:
        got = graph.preview(one, "phone", S1, f["file"])
        assert any(r["hit"] for r in got["rows"]), f
        assert all(any(S1 in re.sub(r"\D", "", c) for c in r["cells"]) for r in got["rows"] if r["hit"] and not got["pdf"]), f
    account = graph.preview(one, "account", A_4471)
    assert "4471" in account["file"]             # its own statement comes before others that only mention it
    long = next(x for x in (graph.preview(one, "phone", S1, f["file"]) for f in p["files"]) if x["next"])
    later = graph.preview(one, "phone", S1, long["file"], long["next"])
    assert later["rows"][0]["row_no"] == later["heading"] and later["rows"][1]["row_no"] > long["rows"][-1]["row_no"] - graph.BEFORE - 1
    assert graph.preview(one, "phone", "5999999999") is None and graph.preview(one, "phone", S1, "../secret.csv") is None


def test_pdf_page_is_drawn(one):
    f = db.one("SELECT path FROM source_files WHERE case_id = %s AND kind = 'native PDF' LIMIT 1", one)["path"]
    assert graph.page_image(one, f, 1, S1).startswith(b"\x89PNG")
    assert graph.page_image(one, f, 99, S1) is None and graph.page_image(one, "../x.pdf", 1, S1) is None


def test_preview_of_the_rows_of_a_payment(one, money):
    for e in money["edges"]:
        for s in e["proof"]:
            p = graph.preview_rows(one, s["file"], {(s["page"], s["row_no"])})
            assert p["total"] == 1 and sum(r["hit"] for r in p["rows"]) == 1, s
            if p["pdf"]:
                assert graph.page_image(one, s["file"], s["page"], rows={(s["page"], s["row_no"])}) != graph.page_image(one, s["file"], s["page"])        # the row is marked
    assert graph.preview_rows(one, "../secret.csv", {(None, 1)}) is None


def test_no_law_without_a_fact_and_old_law_for_old_cases(one):
    empty = db.one("INSERT INTO cases (owner, crime_no, incident_date, station, district) SELECT owner, 'LAW/1', incident_date, station, district FROM cases WHERE id = %s RETURNING id", one)["id"]
    try:
        assert facts("legal", empty) == []
    finally:
        db.run("DELETE FROM cases WHERE id = %s", empty)
    day = db.one("SELECT incident_date AS d FROM cases WHERE id = %s", one)["d"]
    db.run("UPDATE cases SET incident_date = '2024-06-30' WHERE id = %s", one)
    try:
        about = [f[2] for f in facts("legal", one)]
        assert "IPC 420" in about and "BNS 318" not in about
    finally:
        db.run("UPDATE cases SET incident_date = %s WHERE id = %s", day, one)


def test_two_people_with_one_name_are_asked_about(one):
    f = db.one("SELECT file_id FROM subscribers WHERE case_id = %s LIMIT 1", one)["file_id"]
    db.run("INSERT INTO subscribers (case_id, file_id, row_no, phone, name, raw) VALUES (%s, %s, 99, '5000000098', 'Ravi Test', 'x')", one, f)
    try:
        with pytest.raises(MissingArgument, match="which_phone"):
            facts("top_contacts", one, subject=Item("H", "Ravi Test"))
    finally:
        db.run("DELETE FROM subscribers WHERE phone = '5000000098'")


def test_every_fact_can_be_worded_in_both_languages(one):
    analysis.connect()
    for name, tool in REGISTRY.items():
        kw = {"subject": P(S1)} if "subject" in tool.needs else {}
        kw |= {"other": P(HELPER)} if "other" in tool.needs else {}
        for lang in ("en", "ta"):
            assert render(tool.call(one, **kw), lang).text
    assert VICTIM


def test_an_amount_with_above_or_below_finds_every_such_payment(one):
    def amounts(v):
        return {int(re.sub(r"\D", "", value)) for label, value, _ in facts("find_transactions", one, subject=Item("M", v), limit=50) if label.startswith("tx_")}
    everything, above = amounts("≥0"), amounts("≥200000")
    assert above == {n for n in everything if n >= 200000} and {200000, 250000, 480000} <= above
    assert amounts("≤10000") == {n for n in everything if n <= 10000} != set()
    assert amounts("200000") == {200000}
    assert facts("money_trail", one, subject=Item("M", "≥200000")) == facts("find_transactions", one, subject=Item("M", "≥200000"))      # all of them, not one


def test_round_amounts_are_the_only_ones_listed(one):
    r = REGISTRY["find_transactions"].call(one, limit=50, round_only=True)
    amounts = [int(re.sub(r"\D", "", f.value)) for f in r.facts if f.label.startswith("tx_")]
    assert 480000 in amounts and all(a >= 10000 and a % 1000 == 0 for a in amounts)
    assert len(amounts) < len(REGISTRY["find_transactions"].call(one, limit=50).facts)
    assert "₹10,000 or more" in render(r, "en").text and "₹10,000" in render(r, "ta").text


def test_places_come_only_from_the_phones_own_record(one):
    r = REGISTRY["locations"].call(one, subject=Item("P", S1))
    assert "Anna Nagar" in render(r, "en").text and r.facts[0].sources
    for other in (S2, HELPER):                  # no towers in their records: S1's tower must not be shown as theirs
        assert REGISTRY["locations"].call(one, subject=Item("P", other)).facts == []
