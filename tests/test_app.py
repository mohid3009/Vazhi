"""Login, roles, chat with real records, documents and exports, through the web routes."""
import hashlib
import io
import json
import re
import time

import docx
import pypdf
import pytest
from fastapi.testclient import TestClient

from app import db, docs, main
from app.ai.server import ModelInfo, ModelUnavailable, NotHeard
from sample.generate import A_4471, A_7750, S1
from tests.conftest import own_database

PASSWORD = "test-only-password"


class Model:
    """Stands in for the language model. Always picks `line`."""
    info = ModelInfo("fake", "1", "0" * 64)
    line, up, hears = "case_summary none none all 10", True, True

    def ready(self): return self.up
    def start(self): pass
    def stop(self): pass

    def transcribe(self, sound, lang):
        if not self.up:
            raise ModelUnavailable("down")
        if not sound:
            raise NotHeard
        return f"{lang} {len(sound)}"

    def complete(self, system, user, schema, *a, **k):
        if not self.up:
            raise ModelUnavailable("down")
        return json.dumps(self.line if schema and schema["type"] == "string" else {"text": ""})


def client() -> TestClient:
    return TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)


def sign_in(name: str) -> TestClient:
    c = client()
    assert c.post("/api/login", json={"username": name, "password": PASSWORD}).status_code == 200
    return c


def choose_password(name: str, given: str) -> None:
    c = client()
    assert c.post("/api/login", json={"username": name, "password": given}).status_code == 200
    assert c.get("/api/cases").json() == {"error": "change_password"}           # a password someone else knows opens nothing
    assert c.post("/api/password", json={"old": given, "password": given}).status_code == 422
    assert c.post("/api/password", json={"old": "wrong", "password": PASSWORD}).status_code == 422
    assert c.post("/api/password", json={"old": given, "password": PASSWORD}).status_code == 200
    assert c.get("/api/cases").status_code == 200


@pytest.fixture(scope="module")
def empty(database, tmp_path_factory):
    """The first start is tested here, and other tests leave accounts behind."""
    with own_database(tmp_path_factory.mktemp("app")):
        yield


@pytest.fixture(scope="module")
def people(empty, folders):
    main.model = Model()
    main.startup()
    c = client()
    assert c.get("/api/state").json()["setup"] is True
    assert c.post("/api/setup", json={"username": "admin", "password": PASSWORD}).status_code == 200
    assert c.post("/api/setup", json={"username": "again", "password": PASSWORD}).status_code == 403
    boss = sign_in("admin")
    for n in ("officer", "colleague"):
        assert boss.post("/api/users", json={"username": n, "password": "first-" + PASSWORD, "full_name": f"Test {n}"}).status_code == 200
        choose_password(n, "first-" + PASSWORD)
    me = sign_in("officer")
    new = {"crime_no": "101/2026", "incident_date": "2026-11-12", "station": "Test Station", "district": "Chennai", "description": "Synthetic case"}
    case = me.post("/api/cases", json=new).json()["id"]
    url = f"/api/cases/{case}"
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in folders["one"].rglob("*") if p.is_file()}
    files = me.post(f"{url}/folder", json={"path": str(folders["one"])}).json()
    assert len(files) == 14 and not any(f["rows_read"] for f in files)          # nothing is parsed before the officer confirms
    ready = [{"id": f["id"], "record_type": f["record_type"]} for f in files if f["status"] == "ready" and f["record_type"] != "Other"]
    assert me.post(f"{url}/import", json=ready).json() == {"queued": 11}
    for _ in range(200):
        files = me.get(f"{url}/files").json()
        if not any(f["status"] in ("queued", "importing") for f in files):
            break
        time.sleep(0.1)
    assert sum(f["status"] == "imported" for f in files) == 11
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in folders["one"].rglob("*") if p.is_file()}
    return {"admin": boss, "me": me, "other": sign_in("colleague"), "case": case, "url": url, "folder": folders["one"]}


def test_the_chosen_language_and_colours_are_kept(people):
    assert client().get("/api/state").json()["look"] == {"lang": "en", "theme": "light"}
    assert client().post("/api/look", json={"lang": "ta", "theme": "dark"}).status_code == 200         # before signing in too
    assert client().get("/api/state").json()["look"] == {"lang": "ta", "theme": "dark"}
    assert client().post("/api/look", json={"lang": "<b>", "theme": "dark"}).status_code == 422
    assert not {"lang", "theme"} & set(str(people["admin"].get("/api/settings").json()).replace("'", " ").split())


def test_login_is_needed_and_wrong_passwords_are_slowed(people):
    assert client().get("/api/cases").status_code == 401
    c = client()
    codes = [c.post("/api/login", json={"username": "nobody", "password": "x"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    stored = db.one("SELECT password_hash FROM users WHERE username = 'officer'")["password_hash"]
    assert stored.startswith("$2") and PASSWORD not in stored


def test_every_case_route_refuses_admins_and_other_officers(people):
    routes = [(m, r.path) for r in main.app.routes if getattr(r, "path", "").startswith("/api/cases/{case_id}") for m in r.methods]
    assert len(routes) >= 20
    for method, path in routes:
        path = path.replace("{case_id}", str(people["case"])).replace("{file_id}", "1").replace("{doc_id}", "1")
        for who in ("admin", "other"):
            assert people[who].request(method, path, json={}).status_code == 403, (method, path, who)
        assert client().request(method, path, json={}).status_code == 401
    assert people["admin"].get("/api/cases").status_code == 403 and people["admin"].get("/api/templates").status_code == 403


def test_officers_cannot_use_admin_routes(people):
    for path in ("/api/users", "/api/audit", "/api/audit.csv", "/api/settings", "/api/models", "/api/anonymous-export"):
        assert people["me"].get(path).status_code == 403, path


def test_other_websites_cannot_reach_the_app(people):
    assert people["me"].get("/api/cases", headers={"host": "evil.example"}).status_code == 403
    assert people["me"].get("/api/cases", headers={"sec-fetch-site": "cross-site"}).status_code == 403


def test_locks_after_no_activity(people, monkeypatch):
    c = sign_in("officer")
    now = time.monotonic()
    monkeypatch.setattr(main.time, "monotonic", lambda: now + 29 * 60)
    assert c.get("/api/cases", headers={"x-background": "1"}).status_code == 200        # does not count as activity
    monkeypatch.setattr(main.time, "monotonic", lambda: now + 31 * 60)
    r = c.get("/api/cases")
    assert r.status_code == 401 and r.json()["error"] == "locked"


def test_one_folder_for_each_case(people, tmp_path):
    assert people["me"].post(people["url"] + "/folder", json={"path": str(tmp_path)}).status_code == 409


def test_chat_answers_from_records_and_is_restored(people):
    main.model.line = "top_contacts P1 none all 1"
    q, a = people["me"].post(people["url"] + "/ask", json={"text": f"Who did {S1} call the most?"}).json()
    assert "30 calls with 5000000020" in a["text"] and a["sources"][0]["file"].endswith("CDR_5000000001.csv")
    s = a["sources"][0]
    r = people["me"].get(people["url"] + "/row", params={"file": s["file"], "row_no": s["row"]}).json()
    assert S1 in r["raw"] and len(r["sha256"]) == 64
    main.model.line = "top_contacts same none all 1"
    assert "30 calls" in people["me"].post(people["url"] + "/ask", json={"text": "and the same number?"}).json()[1]["text"]
    assert len(sign_in("officer").get(people["url"] + "/messages").json()) == 4


def test_a_summary_of_older_questions_is_stored_for_each_case(people):
    main.model.line = "case_summary none none all 10"
    for _ in range(7):
        people["me"].post(people["url"] + "/ask", json={"text": "case summary"})
    turns = db.one("SELECT count(*) AS n FROM turns WHERE case_id = %s", people["case"])["n"]
    said = people["me"].post(people["url"] + "/ask", json={"text": "What did we discuss earlier?"}).json()[-1]
    assert str(turns) in said["text"] and said["other"]["lang"] == "ta"
    kept = db.one("SELECT summary FROM chat_summaries WHERE case_id = %s", people["case"])["summary"]
    assert kept["questions"] == turns - 4
    again = people["me"].post(people["url"] + "/ask", json={"text": "What did we discuss earlier?"}).json()[-1]
    assert again["text"] == said["text"]            # nothing is counted twice


def test_chat_says_when_there_is_no_record(people):
    main.model.line = "number_profile P1 none all 10"
    a = people["me"].post(people["url"] + "/ask", json={"text": "who owns 5999999999"}).json()[1]
    assert "not in this case's records" in a["text"] and a["sources"] == []


def test_speech_becomes_text_and_is_not_asked_or_kept(people):
    before = people["me"].get(people["url"] + "/messages").json()
    say = lambda who, data, lang="ta": who.post(people["url"] + "/speech", data={"lang": lang}, files={"file": ("speech.wav", data)})
    assert say(people["me"], b"12345").json() == {"text": "ta 5"} and people["me"].get("/api/state").json()["speech"]
    assert say(people["me"], b"").json()["error"] == "not_heard" and say(people["me"], b"1", "fr").status_code == 422
    assert say(people["other"], b"12345").status_code == 403
    main.model.up = False
    try:
        assert say(people["me"], b"1").status_code == 503
    finally:
        main.model.up = True
    assert people["me"].get(people["url"] + "/messages").json() == before


def test_buttons_work_without_the_model(people):
    main.model.up = False
    try:
        a = people["me"].post(people["url"] + "/press", json={"tool": "money_trail", "lang": "ta"}).json()[1]
        assert "₹4,80,000" in a["text"] and a["sources"]
        assert "menu" in people["me"].post(people["url"] + "/ask", json={"text": "hello"}).json()[1]["text"].lower()
    finally:
        main.model.up = True


def test_screens(people):
    me, url = people["me"], people["url"]
    t = me.get(url + "/trail").json()
    assert t["start"]["amount"] == 480000 and len(t["edges"]) == 10 and all(e["proof"][0]["raw"] for e in t["edges"])
    g = me.get(url + "/graph").json()
    assert me.get(url + "/proof", params={"link": g["links"][0]["id"]}).json()[0]["raw"]
    assert me.get(url + "/proof", params={"link": "bad"}).status_code == 404
    p = me.get(url + "/profile", params={"kind": "phone", "value": S1}).json()
    assert p["subscribers"][0]["name"] == "Murugan S" and p["calls"]["n"] == 88
    assert me.get(url + "/transactions", params={"q": "4,80,000"}).json()[0]["debit"] == 480000


# ---------- documents ----------

def _template(people, name):
    return next(t for t in people["me"].get("/api/templates").json() if t["name"] == name)


def test_letter_asks_for_missing_fields_then_fills_everything(people):
    t = _template(people, "Letter to bank")
    body = {"template_id": t["id"], "title": "Letter: bank?", "subject": {"kind": "account", "value": A_7750}}
    r = people["me"].post(people["url"] + "/documents", json=body)
    assert r.status_code == 422 and set(r.json()["fields"]) == {"bank_name", "reply_address", "rank"}
    body["values"] = {"bank_name": "Synthetic Bank", "reply_address": "test@example.invalid", "rank": "Inspector"}
    made = people["me"].post(people["url"] + "/documents", json=body).json()
    assert {(d["format"], d["version"]) for d in made} == {("docx", 1), ("pdf", 1)}
    again = people["me"].post(people["url"] + "/documents", json=body).json()
    assert {d["version"] for d in again} == {2}
    data = {d["format"]: people["me"].get(f"{people['url']}/documents/{d['id']}").content for d in made}
    word = "\n".join(p.text for p in docx.Document(io.BytesIO(data["docx"])).paragraphs)
    pdf = pypdf.PdfReader(io.BytesIO(data["pdf"])).pages[0].extract_text()
    for text in (word, pdf):
        assert A_7750 in text and "101/2026" in text and "Test officer" in text and "{{" not in text
        assert "SHA-256" not in text and "processed extract" not in text
    assert hashlib.sha256(data["pdf"]).hexdigest() == next(d["sha256"] for d in made if d["format"] == "pdf")


@pytest.mark.parametrize("question, template, subject, values, ready", [
    ("generate notice to Airtel", "Letter to telecom operator", None, {"operator": "Airtel"}, False),
    (f"Write a letter to Jio about {S1} from 1/11/2026 to 10/11/2026", "Letter to telecom operator", S1, {"operator": "Jio", "from_date": "01/11/2026", "to_date": "10/11/2026"}, False),
    (f"draft an email to HDFC for account {A_4471}", "Email to bank", A_4471, {"bank_name": "HDFC Bank"}, True),
    ("bank ku statement kettu oru letter ezhudhi kodu", "Letter to bank", None, {}, False),
    (f"ஏர்டெல் நிறுவனத்திற்கு {S1} பற்றி நோட்டீஸ் தயார் செய்", "தொலைத்தொடர்பு நிறுவனத்திற்குக் கடிதம்", S1, {"operator": "Airtel"}, False),
    ("Prepare a case report", "Case report", None, {}, True),
    ("வழக்கு அறிக்கை தயார் செய்", "வழக்கு அறிக்கை", None, {}, True),
    ("Prepare a case report in Tamil", "வழக்கு அறிக்கை", None, {}, True),
    (f"கணக்கு {A_4471} பற்றி வங்கிக்கு மின்னஞ்சல் தயார் செய்", "வங்கிக்கு மின்னஞ்சல்", A_4471, {}, True),
    (f"draft an email to Jio about {S1}", "Email to telecom operator", S1, {"operator": "Jio"}, True),
])
def test_a_document_can_be_asked_for_in_the_chat(people, question, template, subject, values, ready):
    db.run("DELETE FROM turns")                 # nothing earlier to be "that number"
    said = people["me"].post(people["url"] + "/ask", json={"text": question, "lang": "en"}).json()[-1]
    plan = said["document"]
    assert plan["template_id"] == _template(people, template)["id"] and (plan["subject"] or {}).get("value") == subject
    assert plan["values"] == values and plan["ready"] is ready
    assert people["me"].get(people["url"] + "/messages").json()[-1]["text"] == said["text"]


def test_a_document_made_from_the_chat_is_noted_there(people):
    said = people["me"].post(people["url"] + "/ask", json={"text": f"generate notice to Airtel for {S1}"}).json()[-1]["document"]
    body = {"template_id": said["template_id"], "subject": said["subject"], "values": said["values"] | {"reply_address": "test@example.invalid", "rank": "Inspector"}, "title": "From chat", "chat": "en"}
    made = people["me"].post(people["url"] + "/documents", json=body).json()
    word = docx.Document(io.BytesIO(people["me"].get(f"{people['url']}/documents/{made[0]['id']}").content))
    assert "Airtel" in word.paragraphs[1].text and any(S1 in p.text for p in word.paragraphs)
    last = people["me"].get(people["url"] + "/messages").json()[-1]
    assert "version 1" in last["text"] and last["other"]["lang"] == "ta"


def test_unclear_document_requests_are_asked_about(people):
    ask = lambda text: people["me"].post(people["url"] + "/ask", json={"text": text}).json()[-1]
    for text in (f"write a letter to Airtel about {S1} and 5000000099", f"prepare a case report about {S1}", f"write a letter to Airtel about {S1} on 10/11/2026", "Did he notice who called?"):
        assert "document" not in ask(text), text
    people["me"].post(people["url"] + "/ask", json={"text": f"draft a letter to the bank for {A_4471}"})
    assert ask("generate notice to that bank")["document"]["subject"]["value"] == A_4471
    main.model.up = False
    try:
        assert ask("generate notice to Airtel")["document"]
    finally:
        main.model.up = True


def test_report_has_hashes_and_disclaimer(people):
    made = people["me"].post(people["url"] + "/documents", json={"template_id": _template(people, "Case report")["id"]}).json()
    d = docx.Document(io.BytesIO(people["me"].get(f"{people['url']}/documents/{next(x['id'] for x in made if x['format'] == 'docx')}").content))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "This document is a processed extract. Original files are preserved unaltered." in text and A_4471 in text and "possible match, verify" in text
    assert len(d.tables[-1].rows) == 12 and len(d.tables[-1].rows[1].cells[1].text) == 64


def test_tamil_report_has_no_english_notes(people):
    made = people["me"].post(people["url"] + "/documents", json={"template_id": _template(people, "வழக்கு அறிக்கை")["id"]}).json()
    d = docx.Document(io.BytesIO(people["me"].get(f"{people['url']}/documents/{next(x['id'] for x in made if x['format'] == 'docx')}").content))
    text = "\n".join(p.text for p in d.paragraphs)
    assert docs.DISCLAIMER in text and A_4471 in text and "இருக்கலாம், சரிபார்க்கவும்" in text
    for english in ("verify", "row ", "page ", "sheet ", "unknown", "balance"):
        assert english not in text.replace(docs.DISCLAIMER, ""), english


def test_new_built_in_templates_reach_an_old_database_once(people):
    count = lambda: db.one("SELECT count(*) AS n FROM templates WHERE owner IS NULL")["n"]
    before = count()
    db.run("DELETE FROM templates WHERE owner IS NULL AND filename = 'bank-letter-ta.docx'")
    docs.add_sample_templates()
    docs.add_sample_templates()
    assert count() == before == len(docs.sample_templates())


def test_tamil_letter_and_email(people):
    t = next(t for t in people["me"].get("/api/templates").json() if t["lang"] == "ta")
    values = {"reply_address": "test@example.invalid", "rank": "ஆய்வாளர்"}
    made = people["me"].post(people["url"] + "/documents", json={"template_id": t["id"], "subject": {"kind": "phone", "value": S1}, "values": values})
    assert made.status_code == 200, made.text
    made = people["me"].post(people["url"] + "/documents", json={"template_id": _template(people, "Email to bank")["id"], "subject": {"kind": "account", "value": A_4471}}).json()
    assert [d["format"] for d in made] == ["txt"]


def test_own_templates_are_kept_private_and_checked(people):
    def add(name, content, kind="letter"):
        return people["me"].post("/api/templates", data={"name": name, "kind": kind, "lang": "en"}, files={"file": (name, content)})
    d = docx.Document()
    p = d.add_paragraph("Case {{cri")
    p.add_run("me number}} for ")                # Word splits fields like this
    p.add_run("{{Officer Name}}")
    out = io.BytesIO()
    d.save(out)
    new = add("mine.docx", out.getvalue()).json()["id"]
    made = people["me"].post(people["url"] + "/documents", json={"template_id": new}).json()
    got = docx.Document(io.BytesIO(people["me"].get(f"{people['url']}/documents/{made[0]['id']}").content)).paragraphs[0].text
    assert got == "Case 101/2026 for Test officer"
    assert new not in [t["id"] for t in people["other"].get("/api/templates").json()]
    assert "blanks" in add("blank.txt", b"To: ________").json()["reason"]
    assert add("x.pdf", b"%PDF").status_code == 422 and add("x.docx", b"nonsense").status_code == 422


def test_generated_documents_are_never_scanned(people):
    before = len(people["me"].get(people["url"] + "/files").json())
    assert len(people["me"].post(people["url"] + "/scan").json()) == before


# ---------- administrator ----------

def test_audit_has_the_required_events_and_no_edits(people):
    actions = {r["action"] for r in people["admin"].get("/api/audit").json()}
    assert {"login", "login failed", "created case", "assigned folder", "scanned folder", "imported files", "created document", "exported document", "viewed money trail", "asked: top_contacts"} <= actions
    asked = next(r for r in people["admin"].get("/api/audit").json() if r["action"] == "asked: top_contacts")
    assert asked["computer"] and "CDR_5000000001.csv" in asked["files"] and "fake 1 " + "0" * 64 == asked["model"]
    assert people["admin"].get("/api/audit.csv").text.count("\n") > 10
    assert not [r for r in main.app.routes if "audit" in getattr(r, "path", "") and r.methods - {"GET"}]


def test_anonymised_export_removes_everything_identifying(people):
    main.model.line = "clarify none none all 10"
    people["me"].post(people["url"] + "/ask", json={"text": f"did Zebediah of Madurai call {S1} about Murugan S on 12/11/2026?"})
    text = people["admin"].get("/api/anonymous-export").text
    for secret in ("Zebediah", "Madurai", "Murugan", S1, "12/11/2026", "2026", "101/2026", "CDR_"):
        assert secret.lower() not in text.lower(), secret
    assert "P1" in text and "call" in text


def test_anonymous_export_keeps_the_pattern_and_no_identity(people):
    text = people["admin"].get("/api/anonymous-export").text
    held = set()
    for sql in ("SELECT crime_no, station, folder FROM cases", "SELECT subject, other, imei, imsi, cell_id, tower, forwarded_to FROM calls", "SELECT account, party, party_account, ref, narration FROM transactions",
                "SELECT number, bank, holder, phone FROM accounts", "SELECT phone, name, relative, dob, address, id_number, iccid, imei, operator FROM subscribers", "SELECT src_ip, dst_ip, public_ip FROM ip_sessions",
                "SELECT path, sha256 FROM source_files", "SELECT incident_date::text FROM cases", "SELECT to_char(at, 'YYYY-MM-DD') FROM calls", "SELECT date::text FROM transactions"):
        held |= {str(v) for r in db.query(sql) for v in r.values() if v and len(str(v)) > 3} - {"INTEREST"}        # a kind of payment, not a person
    assert len(held) > 60 and "balance" not in text
    for value in held:
        assert not re.search(rf"(?<![\w]){re.escape(value)}(?![\w])", text, re.I), value
    case = json.loads(text)["cases"][0]
    a = db.query("SELECT account FROM transactions WHERE case_id = %s ORDER BY id", int(people["url"].split("/")[-1]))
    same = lambda xs: [xs.index(x) for x in xs]
    assert same([t["account"] for t in case["transactions"]]) == same([r["account"] for r in a])       # the same account keeps one label


def test_model_update_checks_the_hash_and_keeps_the_old_one(people, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "MODELS", tmp_path / "models")
    (tmp_path / "models").mkdir()
    package = tmp_path / "usb"
    package.mkdir()
    (package / "m.gguf").write_bytes(b"synthetic")
    m = {"name": "new", "version": "2", "base_model": "b", "licence": "l", "file": "m.gguf", "sha256": "0" * 64, "runtime": "evil.exe"}
    put = lambda: (package / "manifest.json").write_text(json.dumps(m)) and people["admin"].post("/api/models", json={"path": str(package)})
    assert put().json()["error"] == "model_hash" and not list((tmp_path / "models").iterdir())
    m["sha256"] = hashlib.sha256(b"synthetic").hexdigest()
    assert put().json() == {"id": "new-2/manifest.json"}
    assert "evil" not in (tmp_path / "models/new-2/manifest.json").read_text()
    assert put().status_code == 409
    m["file"] = "../m.gguf"
    assert put().status_code == 422


def test_settings_are_checked(people):
    assert people["admin"].put("/api/settings", json={"lock_minutes": 0}).status_code == 422
    assert people["admin"].put("/api/settings", json={"password": 1}).status_code == 422
    assert people["admin"].put("/api/settings", json={"lock_minutes": 30}).status_code == 200


def test_errors_never_show_case_data(people, monkeypatch):
    monkeypatch.setattr(main.graph, "graph", lambda c: 1 / 0)
    r = people["me"].get(people["url"] + "/graph")
    assert r.status_code == 500 and r.json() == {"error": "unexpected", "code": "ZeroDivisionError"}


def test_a_reset_password_is_logged_and_must_be_replaced(people):
    user = next(u for u in people["admin"].get("/api/users").json() if u["username"] == "colleague")
    assert people["admin"].patch(f"/api/users/{user['id']}", json={"password": "reset-" + PASSWORD}).status_code == 200
    choose_password("colleague", "reset-" + PASSWORD)
    people["other"] = sign_in("colleague")
    actions = [r["action"] for r in people["admin"].get("/api/audit").json()]
    assert "reset password of colleague" in actions and "changed own password" in actions


def test_every_look_at_evidence_is_logged(people):
    me, url = people["me"], people["url"]
    files = me.get(f"{url}/files").json()
    bad = next(f for f in files if f["rows_rejected"])
    for path, action in (("/matches", "viewed shared records"), ("/transactions", "searched transactions"), (f"/files/{bad['id']}/rejected", "viewed rejected rows"),
                         ("/messages", "opened chat history")):
        assert me.get(url + path).status_code == 200
        assert people["admin"].get("/api/audit").json()[0]["action"] == action


def test_a_trail_can_start_from_the_record_shown_in_chat(people):
    me, url = people["me"], people["url"]
    x = me.get(f"{url}/transactions?q=245000").json()[0]
    params = {"file": x["file"], "row_no": x["row_no"], **({"page": x["page"]} if x["page"] else {})}
    assert me.get(f"{url}/trail", params=params).json()["start"]["amount"] == 245000
    assert me.get(f"{url}/trail", params={"file": "none.csv", "row_no": 1}).status_code == 404


def test_saved_answers_are_kept_in_both_languages(people):
    a = people["me"].post(people["url"] + "/press", json={"tool": "case_summary", "lang": "ta"}).json()[1]
    assert a["other"]["lang"] == "en" and a["other"]["text"].startswith("Evidence gathered so far") and "இதுவரை" in a["text"]
    assert people["me"].post(people["url"] + "/ask", json={"text": "summarise the case"}).json()[1]["other"]["lang"] == "ta"


def test_a_case_is_shared_between_officers_with_a_password(people):
    me, other, url = people["me"], people["other"], people["url"]
    assert other.post(f"{url}/share", json={"password": PASSWORD}).status_code == 403
    assert me.post(f"{url}/share", json={"password": "short"}).status_code == 422
    r = me.post(f"{url}/share", json={"password": PASSWORD})
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('.casefile"')
    send = lambda password: other.post("/api/case-import", data={"password": password}, files={"file": ("x.casefile", r.content)})
    assert send("wrong password").json() == {"error": "bad_package"}
    new = send(PASSWORD).json()["id"]
    assert [f["path"] for f in other.get(f"/api/cases/{new}/files").json()] == [f["path"] for f in me.get(f"{url}/files").json()]
    assert me.get(f"/api/cases/{new}").status_code == 403          # it is the receiver's case now
    mine, theirs = me.get(f"{url}/documents").json(), other.get(f"/api/cases/{new}/documents").json()
    assert len(mine) == len(theirs)
    assert all(other.get(f"/api/cases/{new}/documents/{d['id']}").status_code == 200 for d in theirs)
    actions = {a["action"] for a in people["admin"].get("/api/audit").json()}
    assert {"shared case", "received case"} <= actions


def test_all_of_a_long_chat_can_be_read_again(people):
    case = people["me"].post("/api/cases", json={"crime_no": "LONG/1", "incident_date": "2026-11-12", "station": "S", "district": "D"}).json()["id"]
    me = db.one("SELECT owner FROM cases WHERE id = %s", case)["owner"]
    with db.connect() as c:
        c.cursor().executemany("INSERT INTO messages (case_id, user_id, role, text) VALUES (%s, %s, 'officer', %s)", [(case, me, str(n)) for n in range(1100)])
    seen, before = [], ""
    for _ in range(3):
        part = people["me"].get(f"/api/cases/{case}/messages{before}").json()
        seen, before = part + seen, f"?before={part[0]['id']}"
    assert [m["text"] for m in seen] == [str(n) for n in range(1100)]
