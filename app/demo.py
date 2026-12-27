"""Demo mode: made-up cases and sign-in without a password, in a data folder of its own.

    python -m app.desktop --demo

Delete the data-demo folder to start the demo afresh.
"""
import secrets
from pathlib import Path

import bcrypt

from app import db, intake
from sample import chennai_2024
from sample.generate import generate, paper

FOLDER = db.ROOT / "data-demo"
USERS = {"IO": ("demo-officer", "Demo officer"), "ADMIN": ("demo-admin", "Demo administrator")}
on = False


class RealData(Exception):
    """This folder has real accounts, so it must never open without a password."""


def prepare() -> None:
    """Call after the database is up. Safe to run at every start."""
    global on
    names = [name for name, _ in USERS.values()]
    if db.one("SELECT 1 FROM users WHERE username <> ALL(%s) LIMIT 1", names):
        raise RealData
    for role, (name, full) in USERS.items():        # nobody knows these passwords: the demo buttons are the only way in
        db.run("INSERT INTO users (username, full_name, role, password_hash) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
               name, full, role, bcrypt.hashpw(secrets.token_bytes(32).hex().encode(), bcrypt.gensalt(4)).decode())
    owner = db.one("SELECT id FROM users WHERE username = %s", USERS["IO"][0])["id"]
    folders = db.DATA / "sample"
    # the fullest case last, so it is listed first
    for crime_no, date, station, about, make in (
            ("102/2026", "2026-11-12", "Demo Station", "One phone's calls only. It shares a number with 101/2026.", lambda: generate(folders)["two"]),
            (chennai_2024.CRIME_NO, chennai_2024.INCIDENT, "Practice case", chennai_2024.ABOUT, lambda: chennai_2024.generate(folders)),
            ("101/2026", "2026-11-12", "Demo Station", "Start here. Calls, internet use, subscriber forms and bank statements.", lambda: generate(folders)["one"])):
        if db.one("SELECT 1 FROM cases WHERE crime_no = %s", crime_no):
            continue
        case = db.one("INSERT INTO cases (owner, crime_no, incident_date, station, district, description, folder) VALUES (%s, %s, %s, %s, 'Chennai', %s, %s) RETURNING id",
                      owner, crime_no, date, station, about, str(make()))["id"]
        intake.scan(case)
        intake.choose(case, db.query("SELECT id, record_type FROM source_files WHERE case_id = %s AND status = 'ready' AND record_type <> 'Other'", case))
        while intake.work_once():
            pass
    case = db.one("SELECT id, folder FROM cases WHERE crime_no = '101/2026'")
    paper(Path(case["folder"]))         # one scanned paper that is not read yet, also in a demo made by an older version
    intake.scan(case["id"])
    on = True
