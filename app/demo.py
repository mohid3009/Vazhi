"""Demo mode: made-up cases and sign-in without a password, in a data folder of its own.

    python -m app.desktop --demo

Delete the data-demo folder to start the demo afresh.
"""
import secrets

import bcrypt

from app import db, intake
from sample.generate import generate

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
    if not db.one("SELECT 1 FROM cases LIMIT 1"):
        owner = db.one("SELECT id FROM users WHERE username = %s", USERS["IO"][0])["id"]
        folders = generate(db.DATA / "sample")
        for which, crime_no, about in (("two", "102/2026", "One phone's calls only. It shares a number with 101/2026."),
                                       ("one", "101/2026", "Start here. Calls, internet use, subscriber forms and bank statements.")):        # the fuller case last, so it is listed first
            case = db.one("INSERT INTO cases (owner, crime_no, incident_date, station, district, description, folder) VALUES (%s, %s, '2026-11-12', 'Demo Station', 'Chennai', %s, %s) RETURNING id",
                          owner, crime_no, about, str(folders[which]))["id"]
            intake.scan(case)
            intake.choose(case, db.query("SELECT id, record_type FROM source_files WHERE case_id = %s AND status = 'ready' AND record_type <> 'Other'", case))
            while intake.work_once():
                pass
    on = True
