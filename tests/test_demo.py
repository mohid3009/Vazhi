"""The demo opens without a password, so it must never open anything real."""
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
    assert client().post("/api/demo/IO").status_code == 404 and not client().get("/api/state").json()["demo"]       # off unless asked for
    try:
        demo.prepare()
        demo.prepare()          # a second start adds nothing
        c = client()
        assert c.post("/api/demo/IO").status_code == 200
        assert "session" not in c.cookies           # or entering the demo would sign the officer out of the real window
        cases = c.get("/api/cases").json()
        assert [x["crime_no"] for x in cases] == ["101/2026", "STUDY 1/2024", "102/2026"]
        assert cases[0]["files"] == 11 and cases[1]["files"] == 15 and cases[2]["files"] == 1
        assert c.get(f"/api/cases/{cases[0]['id']}/trail").json()["edges"]
        assert c.get("/api/users").status_code == 403
        assert client().post("/api/demo/ADMIN").status_code == 200 and client().post("/api/demo/OTHER").status_code == 422
        demo.on = False
        db.run("INSERT INTO users (username, role, password_hash) VALUES ('real', 'IO', 'x')")
        with pytest.raises(demo.RealData):
            demo.prepare()
        assert not demo.on and client().post("/api/demo/IO").status_code == 404
    finally:
        demo.on = False
