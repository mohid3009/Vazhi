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
    assert client().post("/api/demo/admin").status_code == 404 and not client().get("/api/state").json()["demo"]       # off unless asked for
    try:
        demo.prepare()
        db.run("UPDATE users SET username = 'demo-officer', password_hash = 'x', active = false WHERE role = 'IO'")
        demo.prepare()          # a second start adds nothing, and brings an older demo's officer up to date
        c = client()
        assert c.post("/api/login", json={"username": "officer1", "password": "wrong"}).status_code == 401
        assert c.post("/api/login", json={"username": "officer1", "password": "oficer123"}).status_code == 200
        assert "session" not in c.cookies           # or entering the demo would sign the officer out of the real window
        cases = c.get("/api/cases").json()
        assert [x["crime_no"] for x in cases] == ["101/2026", "STUDY 1/2024", "102/2026"]
        assert cases[0]["files"] == 11 and cases[1]["files"] == 15 and cases[2]["files"] == 1
        assert c.get(f"/api/cases/{cases[0]['id']}/trail").json()["edges"]
        assert c.get("/api/users").status_code == 403
        assert client().post("/api/demo/admin").status_code == 200 and client().post("/api/demo/IO").status_code == 405
        demo.on = False
        db.run("INSERT INTO users (username, role, password_hash) VALUES ('real', 'IO', 'x')")
        with pytest.raises(demo.RealData):
            demo.prepare()
        assert not demo.on and client().post("/api/demo/admin").status_code == 404
        db.run("DELETE FROM users WHERE username = 'real'")
        db.run("UPDATE users SET role = 'ADMIN' WHERE username = 'officer1'")         # a real first account with the demo's name
        with pytest.raises(demo.RealData):
            demo.prepare()
    finally:
        demo.on = False
