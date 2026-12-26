"""Case records with nothing left that points to a person, for the team that improves the model.

Numbers and names become labels such as P1 or A3. The same number has the same label everywhere in one file, so the
pattern of calls and payments stays readable. The list of who is who is never saved. Free text, addresses, towers,
balances, banks and operators are left out. Each case's dates move by its own secret number of days, clock times
lose their seconds and amounts keep two figures, so a row cannot be looked up in the original records.
"""
import secrets
from collections import defaultdict
from datetime import datetime, timedelta

from app import db

_MODES = {"UPI", "IMPS", "NEFT", "RTGS", "ATM", "CASH", "CHQ", "CHEQUE", "POS", "ECOM", "CHARGES", "INTEREST"}       # a bank may write anything else here


def _about(amount) -> int | None:
    return None if amount is None else int(float(f"{float(amount):.2g}"))


def cases() -> list[dict]:
    labels: dict[str, dict[str, str]] = defaultdict(dict)

    def label(kind: str, value) -> str | None:
        key = "".join(str(value or "").upper().split())
        return labels[kind].setdefault(key, f"{kind}{len(labels[kind]) + 1}") if key else None

    out = []
    # ponytail: everything is held in memory at once. Write the file row by row if a station's cases ever get too big for that.
    for n, case in enumerate(db.query("SELECT id, incident_date FROM cases ORDER BY id"), 1):
        back = timedelta(days=365 + secrets.randbelow(3000))
        day = lambda d: f"{d - back:%Y-%m-%d}" if d else None
        minute = lambda d: f"{d - back:%Y-%m-%d %H:%M}" if d else None
        rows = lambda table: db.query(f"SELECT * FROM {table} WHERE case_id = %s ORDER BY id", case["id"])
        out.append({
            "case": n, "incident_date": day(case["incident_date"]),
            "calls": [{"from": label("P", r["subject"]), "with": label("P" if r["other_kind"] == "phone" else "S", r["other"]), "direction": r["direction"], "at": minute(r["at"]), "seconds": r["duration"],
                       "type": "sms" if "sms" in (r["call_type"] or "").lower() else "call", "handset": label("H", r["imei"]), "place": label("L", r["cell_id"] or r["tower"]), "forwarded_to": label("P", r["forwarded_to"])} for r in rows("calls")],
            "transactions": [{"account": label("A", r["account"]), "at": minute(datetime.combine(r["date"], r["time"])) if r["time"] else day(r["date"]), "out": _about(r["debit"]), "in": _about(r["credit"]),
                              "mode": r["mode"] if r["mode"] in _MODES else None, "with_name": label("N", r["party"]), "with_account": label("A", r["party_account"]), "reference": label("R", r["ref"])} for r in rows("transactions")],
            "accounts": [{"account": label("A", r["number"]), "holder": label("N", r["holder"]), "phone": label("P", r["phone"])} for r in rows("accounts")],
            "subscribers": [{"phone": label("P", r["phone"]), "name": label("N", r["name"]), "handset": label("H", r["imei"])} for r in rows("subscribers")],
            "internet": [{"phone": label("P", r["subject"]), "from": label("I", r["public_ip"] or r["src_ip"]), "to": label("I", r["dst_ip"]), "port": r["dst_port"], "at": minute(r["started"]),
                          "until": minute(r["ended"]), "bytes": _about(r["bytes"]), "handset": label("H", r["imei"])} for r in rows("ip_sessions")],
        })
    return out
