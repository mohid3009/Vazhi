"""Everyone may know the demo's password, so it must never open anything real."""
import pytest
from fastapi.testclient import TestClient

from app import db, demo, main


def client():
    return TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)


@pytest.fixture
def empty_folder(database, tmp_path):
    """Other tests leave accounts behind, and a demo must refuse those. The shared database comes back afterwards."""
    shared = db.DATA
    db.stop()
    db.start(tmp_path)
    yield
    db.stop()
    db.start(shared)


def test_the_demo_is_ready_and_stays_apart_from_real_accounts(empty_folder):
    assert not client().get("/api/state").json()["demo"]       # off unless asked for
    try:
        demo.prepare()
        db.run("UPDATE users SET username = CASE role WHEN 'IO' THEN 'demo-officer' ELSE 'demo-admin' END, password_hash = 'x', active = false")
        demo.prepare()          # a second start adds nothing, and brings an older demo's officer up to date
        c = client()
        assert c.post("/api/login", json={"username": "officer1", "password": "wrong"}).status_code == 401
        assert c.post("/api/login", json={"username": "officer1", "password": "officer123"}).status_code == 200
        assert "session" not in c.cookies           # or entering the demo would sign the officer out of the real window
        cases = c.get("/api/cases").json()
        assert [x["crime_no"] for x in cases] == ["101/2026", "STUDY 1/2024", "102/2026"]
        assert cases[0]["files"] == 11 and cases[1]["files"] == 15 and cases[2]["files"] == 1
        assert c.get(f"/api/cases/{cases[0]['id']}/trail").json()["edges"]
        assert c.get("/api/users").status_code == 403
        assert not c.get("/api/state").json()["user"]["toured"]
        assert c.post("/api/toured").status_code == 200 and c.get("/api/state").json()["user"]["toured"]          # the tour opens by itself once
        assert client().post("/api/toured").status_code == 401
        assert [client().post("/api/login", json=x).status_code for x in client().get("/api/state").json()["demo"]] == [200, 200]        # the sign-in page shows logins that work
        boss = client()
        assert boss.post("/api/login", json={"username": "admin1", "password": "admin123"}).status_code == 200 and len(boss.get("/api/users").json()) == 2
        db.run("INSERT INTO users (username, role, password_hash) VALUES ('added', 'IO', 'x')")
        demo.prepare()          # officers added while showing the demo do not lock it
        demo.on = False
        db.run("UPDATE users SET full_name = 'A real person' WHERE role = 'ADMIN'")         # a real administrator with the demo's name
        with pytest.raises(demo.RealData):
            demo.prepare()
        assert not demo.on
    finally:
        demo.on = False
