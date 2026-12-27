"""Follows a payment from account to account, and says how sure each step is.

match is one of:
  matched   the same bank reference and amount are in both statements
  named     the statement names the receiving account
  missing   it names an account whose statement covers that day but does not show the money
  possible  same amount at about the same time. Never more than a lead.
  unknown   nothing was found
  ends      cash, cheque, shop or bank charge

An edge is also marked possible if it was only reached through a possible match.
"""
from collections import defaultdict
from datetime import datetime, time

from app import db

ENDS = {"ATM", "CASH", "CHEQUE", "POS", "CHARGES", "INTEREST"}
MAX_HOPS, MAX_ACCOUNTS = 6, 200
REF_DAYS = 3                # days a bank may take to credit a payment. The same reference later is another payment
CLOCK_SLACK = 2             # minutes a receiving bank's clock may run behind


def source(t: dict) -> dict:
    return {k: t[k] for k in ("case_id", "file", "row_no", "page")}


class Book:
    """All statements of one case."""

    def __init__(self, case_id: int):
        rows = db.query("SELECT t.*, f.path AS file FROM tx t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s", case_id)
        self.minutes, self.hours = db.setting("match_minutes"), db.setting("follow_hours")
        self.rapid = db.setting("rapid_percent"), db.setting("rapid_minutes")
        self.round_minimum = db.setting("round_minimum")
        self.rows = {t["id"]: t for t in rows}
        self.accounts: dict[str, list[dict]] = defaultdict(list)
        self.credits: dict = defaultdict(list)
        self.refs: dict[str, list[dict]] = defaultdict(list)
        for t in rows:
            self.accounts[t["account"]].append(t)
            if t["credit"]:
                self.credits[t["credit"]].append(t)
                if t["ref"]:
                    self.refs[t["ref"]].append(t)
        for ts in self.accounts.values():
            timed = all(t["time"] for t in ts)
            ts.sort(key=lambda t: (t["date"], t["time"] if timed else time(), t["file_id"], t["seq"]))
        self.place = {t["id"]: i for ts in self.accounts.values() for i, t in enumerate(ts)}
        self.details = {}
        self.periods = defaultdict(list)
        for a in db.query("SELECT * FROM accounts WHERE case_id = %s ORDER BY id", case_id):
            self.details.setdefault(a["number"], a)
            if a["starts"]:
                self.periods[a["number"]].append((a["starts"], a["ends"]))
        # Credits that are already explained by a reference in another statement.
        self.explained = {c["id"] for t in rows if t["debit"] and t["ref"] for c in self.refs[t["ref"]]
                          if c["account"] != t["account"] and c["credit"] == t["debit"] and self._same_time(t, c)}

    # ---------- one payment ----------

    def _same_time(self, d: dict, c: dict) -> bool:
        return -1 <= (c["date"] - d["date"]).days <= REF_DAYS

    def _near(self, d: dict, c: dict) -> bool:
        if d["time"] and c["time"]:
            gap = (datetime.combine(c["date"], c["time"]) - datetime.combine(d["date"], d["time"])).total_seconds() / 60
            return -CLOCK_SLACK <= gap <= self.minutes
        return 0 <= (c["date"] - d["date"]).days <= 1

    def _candidates(self, d: dict, only: set[str] | None = None) -> list[dict]:
        return [c for c in self.credits[d["debit"]] if c["account"] != d["account"] and (only is None or c["account"] in only)
                and c["id"] not in self.explained and not (c["ref"] and d["ref"] and c["ref"] != d["ref"]) and self._near(d, c)]

    def match(self, d: dict) -> list[dict]:
        """Where one debit went. More than one result means they are alternatives."""
        same_ref = [c for c in self.refs.get(d["ref"], []) if c["account"] != d["account"] and self._same_time(d, c)] if d["ref"] else []
        warn = ["ref_amount"] if any(c["credit"] != d["debit"] for c in same_ref) else []
        found = [c for c in same_ref if c["credit"] == d["debit"]]

        def result(kind, credits=(), to=None):
            return [{"match": kind, "credit": c, "to": c["account"], "warnings": warn} for c in credits] or [
                {"match": kind, "credit": None, "to": to, "warnings": warn}]
        if found:
            return result("matched", found)
        if d["mode"] in ENDS:
            return result("ends")
        named = d["party_account"]
        if named and named != d["account"]:
            if named.startswith("X"):           # a masked number is only ever a possible match
                ends = {a for a in self.accounts if a.endswith(named.lstrip("X"))}
                return result("possible", self._candidates(d, ends), named)
            if any(s <= d["date"] <= e for s, e in self.periods[named]):
                hits = self._candidates(d, {named})
                return result("named" if len(hits) == 1 else "possible", hits) if hits else result("missing", to=named)
            return result("named", to=named)
        hits = self._candidates(d)
        return result("possible", hits) if hits else result("unknown")

    def onward(self, c: dict) -> list[tuple[dict, bool]]:
        """Debits after a credit, until it is used up or the time limit passes. The flag means the money is mixed."""
        ts = self.accounts[c["account"]]
        mixed = c["balance"] is None or c["balance"] - c["credit"] > 0
        out, total = [], 0
        for i in range(self.place[c["id"]] + 1, len(ts)):
            t = ts[i]
            if t["time"] and c["time"]:
                late = (datetime.combine(t["date"], t["time"]) - datetime.combine(c["date"], c["time"])).total_seconds() > self.hours * 3600
            else:
                late = (t["date"] - c["date"]).days > 1
            if late:
                break
            if t["credit"]:
                mixed = True
                continue
            out.append((t, mixed))
            total += t["debit"]
            if total >= c["credit"]:
                break
        return out

    # ---------- indicators to verify ----------

    def is_rapid(self, c: dict) -> list[dict]:
        """The quick debits, if most of a credit left within the time limit."""
        if not c["time"]:
            return []
        percent, minutes = self.rapid
        quick = [t for t, _ in self.onward(c) if t["time"] and
                 (datetime.combine(t["date"], t["time"]) - datetime.combine(c["date"], c["time"])).total_seconds() <= minutes * 60]
        return quick if sum(t["debit"] for t in quick) * 100 >= c["credit"] * percent else []

    def is_round(self, amount) -> bool:
        return amount >= self.round_minimum and amount % 1000 == 0

    def roots(self) -> list[dict]:
        """Likely first payments: from accounts that no other loaded statement pays into."""
        fed = {self.rows[i]["account"] for i in self.explained}
        debits = [t for t in self.rows.values() if t["debit"] and t["mode"] not in ENDS]
        return sorted([t for t in debits if t["account"] not in fed] or debits, key=lambda t: (-t["debit"], t["date"], t["id"]))


def trail(case_id: int, tx_id: int, book: Book | None = None) -> dict:
    book = book or Book(case_id)
    start = book.rows[tx_id]
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    limits: set[str] = set()

    def node(nid: str, column: int, kind: str, number: str | None = None) -> dict:
        if nid not in nodes:
            info = book.details.get(number, {})
            held = number in book.accounts
            nodes[nid] = {"id": nid, "column": column, "kind": kind, "number": number, "holder": info.get("holder"), "bank": info.get("bank"),
                          "held": held, "rapid": False}
        return nodes[nid]

    node(f"account:{start['account']}", 0, "account", start["account"])
    followed, seen_credits = {start["id"]}, set()
    leads: dict[int, list[int]] = defaultdict(list)         # transaction -> the ones it certainly led to
    queue = [(start, False, 0)] if start["debit"] else []

    def follow(c: dict, column: int) -> None:
        if c["id"] in seen_credits:
            return
        seen_credits.add(c["id"])
        nodes[f"account:{c['account']}"]["rapid"] |= bool(book.is_rapid(c))
        for t, mixed in book.onward(c):
            leads[c["id"]].append(t["id"])
            if t["id"] not in followed:
                followed.add(t["id"])
                queue.append((t, mixed, column))

    if start["credit"]:
        follow(start, 0)
    while queue:
        d, mixed, column = queue.pop(0)
        if column >= MAX_HOPS:
            limits.add("hops")
            continue
        for m in book.match(d):
            c = m["credit"]
            if m["match"] in ("ends", "unknown"):
                nid = f"{m['match']}:{d['id']}"
                node(nid, column + 1, d["mode"] if m["match"] == "ends" else "unknown")
            else:
                nid = f"account:{m['to']}"
                if nid not in nodes and sum(n["kind"] == "account" for n in nodes.values()) >= MAX_ACCOUNTS:
                    limits.add("accounts")
                    continue
                node(nid, column + 1, "account", m["to"])
            if c and m["match"] != "possible":
                leads[d["id"]].append(c["id"])
            edges.append({"id": f"{d['id']}-{c['id'] if c else 'none'}", "source": f"account:{d['account']}", "target": nid, "amount": d["debit"],
                          "date": d["date"], "time": d["time"], "match": m["match"], "from": d["id"], "warnings": m["warnings"], "mixed": mixed, "mode": d["mode"],
                          "round": book.is_round(d["debit"]), "proof": [{**source(t), "raw": t["raw"]} for t in (d, c) if t]})
            if c:
                follow(c, nodes[nid]["column"])

    sure, todo = set(), [start["id"]]
    while todo:
        i = todo.pop()
        if i not in sure:
            sure.add(i)
            todo += leads[i]
    for e in edges:
        e["possible"] = e["match"] == "possible" or e.pop("from") not in sure
        e.pop("from", None)

    first, unknown = [], []
    for n in nodes.values():
        if n["kind"] != "account" or (start["debit"] and n["number"] == start["account"]):
            continue
        incoming = [e for e in edges if e["target"] == n["id"]]
        only_possible = n["number"] != start["account"] and bool(incoming) and all(e["possible"] for e in incoming)
        last = next((t for t in reversed(book.accounts.get(n["number"], [])) if t["balance"] is not None), None)
        if last:
            first.append({"node": n["id"], "number": n["number"], "holder": n["holder"], "balance": last["balance"], "date": last["date"], "time": last["time"],
                          "possible": only_possible, "proof": [{**source(last), "raw": last["raw"]}]})
        else:
            unknown.append({"node": n["id"], "number": n["number"], "received": sum(e["amount"] for e in incoming), "possible": only_possible})
    return {"start": {**source(start), "id": start["id"], "account": start["account"], "amount": start["debit"] or start["credit"], "date": start["date"], "time": start["time"]},
            "nodes": list(nodes.values()), "edges": edges, "limits": sorted(limits),
            "act_first": sorted(first, key=lambda a: -a["balance"]), "no_statement": sorted(unknown, key=lambda a: -a["received"])}
