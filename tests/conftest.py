import time
from contextlib import contextmanager

import pytest

from app import db, intake
from sample.generate import generate


@pytest.fixture(scope="session")
def folders(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("evidence"))


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    db.start(tmp_path_factory.mktemp("data"))
    yield
    db.stop()


@contextmanager
def own_database(folder):
    """An empty database for tests that need one. The shared database comes back afterwards."""
    shared = db.DATA
    db.stop()
    db.start(folder)
    yield
    db.stop()
    db.start(shared)


def add_case(owner: int, folder, crime_no: str) -> int:
    case = db.one("INSERT INTO cases (owner, crime_no, incident_date, station, district, folder) VALUES (%s, %s, '2026-11-12', 'Test Station', 'Chennai', %s) RETURNING id",
                  owner, crime_no, str(folder))["id"]
    intake.scan(case)
    files = db.query("SELECT id, record_type FROM source_files WHERE case_id = %s AND status = 'ready' AND record_type <> 'Other'", case)
    intake.choose(case, files)
    while intake.work_once() or db.one("SELECT 1 FROM source_files WHERE case_id = %s AND status IN ('queued', 'importing') LIMIT 1", case):
        time.sleep(0.01)            # the app's own worker may hold one of the files
    return case


@pytest.fixture(scope="session")
def cases(database, folders):
    owner = db.one("INSERT INTO users (username, role, password_hash) VALUES ('sample_io', 'IO', 'x') RETURNING id")["id"]
    return {"owner": owner, "one": add_case(owner, folders["one"], "101/2026"), "two": add_case(owner, folders["two"], "102/2026")}
