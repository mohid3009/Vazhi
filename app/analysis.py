"""The database queries behind the assistant's tools. Every fact carries the rows it came from."""
from bisect import bisect_left, bisect_right
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import db, graph
from app.ai.answer import message, phrase, provisions
from app.ai.tools import REGISTRY, Fact, Item, MissingArgument, Source, ToolResult, rupees
from app.trail import Book, trail

MAX_SOURCES = 50            # rows cited for one fact. The case screens show the rest.
MAX_DAYS = 92               # days listed in one answer
MIN_CONTACT = 5             # calls that make a contact "frequent"
_CALLS = "SELECT t.case_id, f.path AS file, t.row_no, t.page, t.subject, t.other, t.at, t.forwarded_to FROM call t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s"


def day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _at(d: dict) -> str:
    return day(d["date"]) + (f" {d['time']:%H:%M}" if d["time"] else "")


class _Facts(list):
    def put(self, label: str, value, about: str, rows: list[dict]) -> None:
        sources = [Source(r["case_id"], r["file"], r["row_no"], r["page"]) for r in rows[:MAX_SOURCES]]
        if sources:         # nothing is stated without a record
            self.append(Fact(f"F{len(self) + 1}", label, str(value), list(dict.fromkeys(sources)), about))


def _limits(period, hours, col: str) -> tuple[str, list]:
    sql, args = "", []
    if period:
        sql, args = f" AND {col}::date BETWEEN %s AND %s", [*period]
    if hours and hours[0] != hours[1] % 24:
        start, end = hours[0], hours[1] % 24 or 24
        sql += f" AND (extract(hour FROM {col}) >= %s {'AND' if start < end else 'OR'} extract(hour FROM {col}) < %s)"
        args += [start, end]
    return sql, args


def _phones(case_id: int, item: Item) -> list[str]:
    if item.kind == "P":
        return [item.value]
    return [r["phone"] for r in db.query("SELECT phone FROM subscribers WHERE case_id = %s AND upper(name) = upper(%s) UNION "
                                         "SELECT phone FROM accounts WHERE case_id = %s AND upper(holder) = upper(%s) AND phone IS NOT NULL ORDER BY 1",
                                         case_id, item.value, case_id, item.value)]


def _phone(case_id: int, item: Item) -> str | None:
    """One number. A name with several numbers may be several people, so ask."""
    found = _phones(case_id, item)
    if len(found) > 1:
        raise MissingArgument("which_phone")
    return found[0] if found else None


def _accounts(case_id: int, item: Item) -> list[str]:
    if item.kind == "A":
        return [item.value]
    return [r["number"] for r in db.query("SELECT DISTINCT number FROM accounts WHERE case_id = %s AND (upper(holder) = upper(%s) OR phone = %s) ORDER BY 1", case_id, item.value, item.value)]


def _side(case_id: int, phone: str) -> tuple[str, str]:
    """Use the phone's own call record if there is one. Otherwise, other people's records of it."""
    own = db.one("SELECT 1 FROM calls WHERE case_id = %s AND subject = %s LIMIT 1", case_id, phone)
    return ("subject", "other") if own else ("other", "subject")


def _result(tool, facts, subject=None, period=None, hours=None):
    return ToolResult(tool, list(facts), period=period, searched_for=str(subject) if subject else None, hours=hours)


# ---------- calls ----------

def number_profile(case_id, *, subject, period=None, hours=None, **_):
    f = _Facts()
    lim, args = _limits(period, hours, "t.at")
    for p in _phones(case_id, subject):
        info = graph.profile(case_id, "phone", p)
        for s in info["subscribers"]:
            f.put("holder", s["name"], p, [s])
            if s["address"]:
                f.put("address", s["address"], p, [s])
        me, _other = _side(case_id, p)
        rows = db.query(f"{_CALLS} AND t.{me} = %s{lim} ORDER BY t.at", case_id, p, *args)
        f.put("call_total", len(rows), p, rows)
        for h in info["handsets"]:
            f.put("handset", h["imei"], p, graph.proof(case_id, f"handset|imei:{h['imei']}|phone:{p}", limit=MAX_SOURCES))
        for a in info["accounts"]:
            f.put("registered_account", a["number"], p, [a])
        for x in ip_sessions(case_id, subject=Item("P", p), limit=3).facts:
            if x.label == "ip_session":
                f.append(replace(x, key=f"F{len(f) + 1}"))
        for c in info["cases"]:
            f.put("also_in_case", c["crime_no"], p, c["rows"])
    return _result("number_profile", f, subject, period, hours)


def top_contacts(case_id, *, subject, period=None, hours=None, limit=10, **_):
    f, p = _Facts(), _phone(case_id, subject)
    if p:
        me, other = _side(case_id, p)
        lim, args = _limits(period, hours, "t.at")
        found: dict = {}
        for r in db.query(f"{_CALLS} AND t.{me} = %s AND t.other_kind = 'phone'{lim} ORDER BY t.at", case_id, p, *args):
            found.setdefault(r[other], []).append(r)
        for n, rows in sorted(found.items(), key=lambda x: (-len(x[1]), x[0]))[:limit]:
            f.put("calls_with", len(rows), n, rows)
        once = [rows[0] for rows in found.values() if len(rows) == 1]
        f.put("one_time", len(once), str(len(found)), once)
    return _result("top_contacts", f, subject, period, hours)


def call_activity(case_id, *, subject, period=None, hours=None, limit=10, **_):
    f, p = _Facts(), _phone(case_id, subject)
    if p:
        me, _other = _side(case_id, p)
        lim, args = _limits(period, hours, "t.at")
        rows = db.query(f"{_CALLS} AND t.{me} = %s{lim} ORDER BY t.at", case_id, p, *args)
        days: dict = {}
        for r in rows:
            days.setdefault(r["at"].date(), []).append(r)
        f.put("call_total", len(rows), p, rows)
        for d, rs in sorted(days.items(), key=lambda x: (-len(x[1]), x[0]))[:min(limit, 3)]:
            f.put("busiest_day", len(rs), day(d), rs)
        earlier, shown = list(days.items())[:-MAX_DAYS], list(days.items())[-MAX_DAYS:]
        for d, rs in shown:
            f.put("day_calls", " – ".join(dict.fromkeys(f"{r['at']:%H:%M}" for r in (rs[0], rs[-1]))), day(d), [rs[0], rs[-1]])
        f.put("more_days", len(earlier), "", [rs[0] for _, rs in earlier])
    return _result("call_activity", f, subject, period, hours)


def calls_between(case_id, *, subject, other, period=None, hours=None, **_):
    f, a, b = _Facts(), _phone(case_id, subject), _phone(case_id, other)
    if a and b:
        lim, args = _limits(period, hours, "t.at")
        sides = [db.query(f"{_CALLS} AND t.subject = %s AND t.other = %s{lim} ORDER BY t.at", case_id, x, y, *args) for x, y in ((a, b), (b, a))]
        rows = max(sides, key=len)          # both records may be loaded: do not count a call twice
        f.put("calls_with", len(rows), b, rows)
        for label, r in (("first_call", rows[:1]), ("last_call", rows[-1:])):
            for x in r:
                f.put(label, f"{x['at']:%H:%M}", day(x["at"]), r)
    return ToolResult("calls_between", list(f), period=period, searched_for=f"{subject.value}, {other.value}", hours=hours)


def call_patterns(case_id, *, subject=None, period=None, hours=None, **_):
    f = _Facts()
    only = _phones(case_id, subject) if subject else None
    who, extra = (" AND t.subject = ANY(%s)", [only]) if only is not None else ("", [])
    lim, args = _limits(period, hours or (0, 5), "t.at")
    night: dict = {}
    for r in db.query(f"{_CALLS}{who} AND t.other_kind = 'phone'{lim} ORDER BY t.at", case_id, *extra, *args):
        night.setdefault(r["subject"], []).append(r)
    for p, rows in sorted(night.items(), key=lambda x: -len(x[1]))[:5]:
        if len(rows) >= 3 or hours:
            f.put("night_calls" if not hours else "call_total", len(rows), p, rows)
    if not hours:
        lim, args = _limits(period, None, "t.at")
        forwarded: dict = {}
        days: dict = {}
        for r in db.query(f"{_CALLS}{who}{lim} ORDER BY t.at", case_id, *extra, *args):
            if r["forwarded_to"]:
                forwarded.setdefault((r["subject"], r["forwarded_to"]), []).append(r)
            days.setdefault(r["subject"], {}).setdefault(r["at"].date(), []).append(r)
        for (p, to), rows in list(forwarded.items())[:5]:
            f.put("forwarded", to, p, rows)
        for p, by_day in days.items():
            if len(by_day) < 3:
                continue
            total = sum(map(len, by_day.values()))
            for d, rows in by_day.items():
                usual = (total - len(rows)) / (len(by_day) - 1)
                if len(rows) >= 10 and len(rows) >= 3 * usual and len(f) < 15:
                    f.put("call_spike", len(rows), f"{p}, {day(d)}", rows)
    return _result("call_patterns", f, subject, period, hours)


def calls_near_payments(case_id, *, subject=None, period=None, hours=None, limit=10, **_):
    f, minutes = _Facts(), db.setting("call_payment_minutes")
    book, phones, seen = Book(case_id), None, set()
    txs = list(book.rows.values())
    if subject and subject.kind == "M":
        txs = [t for t in txs if amount_fits(t, subject.value)]
    elif subject and subject.kind == "A":
        txs = [t for t in txs if t["account"] == subject.value]
    elif subject and subject.kind in "PH":
        phones = _phones(case_id, subject)
    if period:
        txs = [t for t in txs if period[0] <= t["date"] <= period[1]]
    untimed = {t["ref"] or t["id"]: t for t in txs if not t["time"]}
    calls, when, span = db.query(f"{_CALLS} AND t.other_kind = 'phone' ORDER BY t.at, t.id", case_id), lambda c: c["at"], timedelta(minutes=minutes)      # read once: a case can hold thousands of payments
    if phones is not None:
        calls = [c for c in calls if c["subject"] in phones or c["other"] in phones]
    for t in sorted([t for t in txs if t["time"]], key=lambda t: (-(t["debit"] or t["credit"]), t["id"])):
        key = t["ref"] or t["id"]
        if key in seen or len(f) >= limit:
            continue
        seen.add(key)
        at = datetime.combine(t["date"], t["time"])
        near = calls[bisect_left(calls, at - span, key=when):bisect_right(calls, at + span, key=when)]
        near = sorted(near, key=lambda c: abs(c["at"] - at))[:6]
        once = {(frozenset((c["subject"], c["other"])), c["at"]): c for c in reversed(near)}       # both phones' records may hold the same call
        for c in [c for c in near if c in once.values()][:3]:
            f.put("call_before" if c["at"] <= at else "call_after", f"{rupees(t['debit'] or t['credit'])}, {_at(t)}", f"{c['subject']} – {c['other']}, {c['at']:%H:%M}", [c, t])
    f.put("no_time", len(untimed), "", list(untimed.values()))
    return _result("calls_near_payments", f, subject, period)


# ---------- money ----------

def amount_fits(t: dict, value: str) -> bool:
    """value is a plain amount, or one with a sign in front: "≥200000" for "2 lakh and above"."""
    n = Decimal(value.lstrip("≥≤"))
    given = [t[k] for k in ("debit", "credit") if t[k]]
    return any(a >= n if value[0] == "≥" else a <= n if value[0] == "≤" else a == n for a in given)


def _fitting(case_id: int, book: Book, items: list[Item], period) -> list[dict]:
    """Payments that fit every amount, account, person and date in the question."""
    rows = [t for t in book.rows.values() if not period or period[0] <= t["date"] <= period[1]]
    amounts = [i.value for i in items if i.kind == "M"]
    signed = [a for a in amounts if a[0] in "≥≤"]
    if signed and len(signed) < len(amounts):
        raise MissingArgument("which_amount")
    if amounts:                 # two limits are a range; two plain amounts are either one
        rows = [t for t in rows if (all if signed else any)(amount_fits(t, a) for a in amounts)]
    for i in items:
        if i.kind != "M":
            accounts = _accounts(case_id, i)
            rows = [t for t in rows if t["account"] in accounts or t["party_account"] in accounts or (i.kind == "H" and (t["party"] or "").upper() == i.value.upper())]
    return rows


def _start(case_id: int, book: Book, subject: Item | None, period, other: Item | None = None) -> tuple[dict | None, list[dict]]:
    """-> (the payment a trail begins at, every payment that fits the question). The largest one is followed."""
    inside = lambda t: not period or period[0] <= t["date"] <= period[1]
    if not subject:
        rows = list(filter(inside, book.roots()))
    elif other or subject.kind == "M":
        rows = _fitting(case_id, book, [i for i in (subject, other) if i], period)
        rows.sort(key=lambda t: (t["debit"] is None, t["date"], t["time"] or datetime.min.time(), t["id"]))
    else:
        rows = [t for a in _accounts(case_id, subject) for t in book.accounts.get(a, []) if inside(t)]
        rows = sorted([t for t in rows if t["credit"]] or rows, key=lambda t: -(t["credit"] or t["debit"]))
    return (rows[0] if rows else None), rows


_EDGE = {"matched": "payment", "named": "payment", "missing": "payment_missing", "possible": "payment_possible", "unknown": "payment_unknown", "ends": "payment_ends"}


def _put_edge(f: _Facts, t: dict, e: dict) -> None:
    number = {n["id"]: n["number"] for n in t["nodes"]}
    if e["possible"] and e["match"] != "possible":          # the step itself is on record, but it may not be this money
        label, about = "payment_after_possible", number[e["source"]]
    else:
        label, about = _EDGE[e["match"]], {"unknown": number[e["source"]], "ends": e["mode"]}.get(e["match"], number[e["target"]])
    f.put(label, rupees(e["amount"]), about, e["proof"])


def _put_balance(f: _Facts, a: dict) -> None:
    f.put("last_balance_possible" if a["possible"] else "last_balance", f"{rupees(a['balance'])} ({_at(a)})", a["number"], a["proof"])


def _trail_facts(f: _Facts, t: dict, most: int = 20) -> None:
    for e in t["edges"][:most]:
        _put_edge(f, t, e)
    left = t["edges"][most:]
    f.put("more_steps", len(left), "", [r for e in left for r in e["proof"]]) if left else None
    for n in t["nodes"]:
        if n["rapid"]:
            rows = [r for e in t["edges"] if n["id"] in (e["source"], e["target"]) for r in e["proof"]]
            f.put("rapid", n["number"], "", rows)
    for a in t["act_first"][:5]:
        _put_balance(f, a)


def money_trail(case_id, *, subject=None, other=None, period=None, **_):
    if any(i and i.value[0] in "≥≤" for i in (subject, other)):        # several payments fit, so list them all rather than follow one
        return find_transactions(case_id, subject=subject, other=other, period=period)
    f, book = _Facts(), Book(case_id)
    start, fitting = _start(case_id, book, subject, period, other)
    if start:
        t = trail(case_id, start["id"], book)
        f.put("trail_start", rupees(start["debit"] or start["credit"]), f"{start['account']}, {_at(start)}", [start])
        shown = {(r["file"], r["row_no"], r["page"]) for e in t["edges"] for r in e["proof"]} | {(start["file"], start["row_no"], start["page"])}
        others = [x for x in fitting if (x["file"], x["row_no"], x["page"]) not in shown]
        f.put("trail_others", len(others), "", others)
        _trail_facts(f, t)
    return _result("money_trail", f, subject, period)


def _minutes(a: dict, b: dict) -> str:
    gap = datetime.combine(b["date"], b["time"]) - datetime.combine(a["date"], a["time"])
    return str(max(1, -(-int(gap.total_seconds()) // 60)))


def find_transactions(case_id, *, subject=None, other=None, period=None, hours=None, limit=10, round_only=False, rapid_only=False, **_):
    f, book = _Facts(), Book(case_id)
    rows, untimed = _fitting(case_id, book, [i for i in (subject, other) if i], period), []
    if round_only:
        rows = [t for t in rows if book.is_round(t["debit"] or t["credit"])]
    if hours and hours[0] != hours[1] % 24:
        start, end = hours[0], hours[1] % 24 or 24
        untimed = [t for t in rows if not t["time"]]
        rows = [t for t in rows if t["time"] and ((start <= t["time"].hour < end) if start < end else (t["time"].hour >= start or t["time"].hour < end))]
    rows.sort(key=lambda t: (t["date"], t["time"] or datetime.min.time(), t["account"], t["seq"]))
    left = {}
    if rapid_only:
        credits = [t for t in rows if t["credit"]]
        untimed += [t for t in credits if not t["time"] and t not in untimed]
        left = {t["id"]: quick for t in credits if (quick := book.is_rapid(t))}
        rows = [t for t in credits if t["id"] in left]
    for t in rows[:limit]:
        f.put("rapid_in" if left else "tx_out" if t["debit"] else "tx_in", rupees(t["credit"] if left else t["debit"] or t["credit"]), f"{t['account']}, {_at(t)}", [t])
        if left:
            quick = left[t["id"]]
            f.put("rapid_out", rupees(sum(x["debit"] for x in quick)), _minutes(t, quick[-1]), quick)
    f.put("more_rows", len(rows) - limit, "", rows[limit:])
    f.put("no_time", len(untimed), "", untimed)
    return replace(_result("find_transactions", f, subject, period, hours), round_from=book.round_minimum if round_only else None, rapid=book.rapid if rapid_only else None)


# ---------- internet, links, whole case ----------

def ip_sessions(case_id, *, subject=None, period=None, hours=None, limit=10, **_):
    f = _Facts()
    lim, args = _limits(period, hours, "t.started")
    if subject and subject.kind == "N":
        lim, args = lim + " AND %s IN (t.src_ip, t.dst_ip, t.public_ip)", [*args, subject.value]
    elif subject:
        lim, args = lim + " AND t.subject = ANY(%s)", [*args, _phones(case_id, subject)]
    groups: dict = {}
    for r in db.query(f"SELECT t.*, f.path AS file FROM ip_sessions t JOIN source_files f ON f.id = t.file_id WHERE t.case_id = %s{lim} ORDER BY t.started", case_id, *args):
        ip = subject.value if subject and subject.kind == "N" else r["public_ip"] or r["src_ip"] or r["dst_ip"]
        groups.setdefault((ip, r["subject"]), []).append(r)
    for (ip, who), rows in sorted(groups.items(), key=lambda x: -len(x[1]))[:limit]:
        f.put("ip_session", len(rows), ip, rows)
        if who:         # shared addresses are common, so give the time and port needed to check
            port = f", port {rows[0]['public_port']}" if rows[0]["public_port"] else ""
            f.put("ip_used_by", f"{who} ({day(rows[0]['started'])} {rows[0]['started']:%H:%M}{port})", ip, rows)
    if subject and subject.kind == "N":
        for m in graph.matches(case_id):
            if m["kind"] == "ip" and m["value"] == subject.value:
                f.put("also_in_case", m["crime_no"], m["value"], m["there"])
    return _result("ip_sessions", f, subject, period, hours)


def locations(case_id, *, subject, period=None, hours=None, limit=10, **_):
    """Towers from the phone's own call record. In someone else's record the tower is theirs, so it is never used."""
    f, p = _Facts(), _phone(case_id, subject)
    if p:
        lim, args = _limits(period, hours, "t.at")
        towers: dict = {}
        for r in db.query(f"{_CALLS.replace('t.forwarded_to', 't.tower, t.cell_id')} AND t.subject = %s AND coalesce(t.tower, t.cell_id) IS NOT NULL{lim} ORDER BY t.at", case_id, p, *args):
            towers.setdefault(r["tower"] or r["cell_id"], []).append(r)
        found = sorted(towers.items(), key=lambda x: -len(x[1]))
        for place, rows in found[:limit]:
            first, last = day(rows[0]["at"]), day(rows[-1]["at"])
            f.put("tower_calls", len(rows), f"{place} ({first if first == last else f'{first} – {last}'})", rows)
        f.put("more_towers", len(found) - limit, "", [rows[0] for _, rows in found[limit:]])
    return _result("locations", f, subject, period, hours)


def _node(case_id: int, item: Item) -> str | None:
    if item.kind in "PH":
        p = _phone(case_id, item)
        return f"phone:{p}" if p else None
    return {"A": f"account:{item.value}", "I": f"imei:{item.value[:14]}"}.get(item.kind)


def _link_fact(f: _Facts, case_id: int, x: dict, me: str | None = None) -> None:
    ends = sorted((x["source"], x["target"]), key=lambda n: n != me)
    a, b = (e.split(":", 1)[1] for e in ends)
    kinds = [e.split(":", 1)[0] for e in ends]
    rows = graph.proof(case_id, x["id"], limit=MAX_SOURCES)
    if x["kind"] == "called":
        f.put("linked_calls", x["count"], f"{a} – {b}", rows)
    elif x["kind"] == "case":
        value, other = (a, b) if kinds[1] == "case" else (b, a)
        f.put("also_in_case", graph.other_cases(case_id)[int(other)], value, rows)
    else:
        phone, thing = (a, b) if kinds[0] == "phone" else (b, a)
        f.put("handset" if x["kind"] == "handset" else "registered_account", thing, phone, rows)


def connections(case_id, *, subject=None, other=None, limit=10, **_):
    f = _Facts()
    if subject and other:
        a, b = _node(case_id, subject), _node(case_id, other)
        for x in (graph.path(case_id, a, b) if a and b else None) or []:
            _link_fact(f, case_id, x, a)
        return replace(_result("connections", f, subject), searched_for=f"{subject.value}, {other.value}")
    g = graph.graph(case_id)
    me = _node(case_id, subject) if subject else None
    users: dict = {}
    for x in g["links"]:
        if x["kind"] == "handset":
            phone, imei = sorted((x["source"], x["target"]), key=lambda n: not n.startswith("phone"))
            users.setdefault(imei, []).append((phone, x))
    for imei, ps in users.items():
        ps = sorted(ps, key=lambda p: p[0] != me)
        if len(ps) > 1 and (not subject or me in (imei, ps[0][0])):
            rows = [r for _, x in ps for r in graph.proof(case_id, x["id"], limit=5)]
            for phone, _x in ps[1:]:
                f.put("shared_handset", phone[6:], ps[0][0][6:], rows)
    if not subject or me:
        mine = [x for x in g["links"] if (me in (x["source"], x["target"]) if me else x["kind"] == "case")]
        for x in sorted(mine, key=lambda x: (x["kind"] == "called", -x["count"]))[:limit]:
            _link_fact(f, case_id, x, me)
    if not subject or subject.kind in "NH":
        for m in graph.matches(case_id):
            if m["verify"] and (not subject or m["value"] == " ".join(subject.value.upper().split())) and len(f) < 25:
                f.put("maybe_in_case", m["crime_no"], m["value"], [*m["here"], *m["there"]])
    return _result("connections", f, subject)


def next_steps(case_id, **_):
    f, book = _Facts(), Book(case_id)
    for r in db.query("SELECT other, count(*) AS n FROM call WHERE case_id = %s AND other_kind = 'phone' AND other NOT IN (SELECT subject FROM calls WHERE case_id = %s) "
                      "GROUP BY 1 HAVING count(*) >= %s ORDER BY 2 DESC, 1 LIMIT 3", case_id, case_id, MIN_CONTACT):
        f.put("step_call_records", r["n"], r["other"], db.query(f"{_CALLS} AND t.other = %s ORDER BY t.at LIMIT 50", case_id, r["other"]))
    told = set()
    for start in book.roots()[:5]:          # ponytail: the five largest first payments. More would crowd out the other steps
        t = trail(case_id, start["id"], book)
        into = lambda nid: [r for e in t["edges"] if e["target"] == nid for r in e["proof"]]
        for a in [a for a in t["no_statement"] if not a["possible"]][:3]:
            if a["number"] not in told and len(f) < 9:
                told.add(a["number"])
                f.put("step_statement", rupees(a["received"]), a["number"], into(a["node"]))
        for e in t["edges"]:
            if len(f) < 9 and e["id"] not in told and e["match"] in ("missing", "possible", "unknown"):
                told.add(e["id"])
                to = next(n["number"] for n in t["nodes"] if n["id"] == (e["source"] if e["match"] == "unknown" else e["target"]))
                f.put({"missing": "step_missing", "possible": "step_verify", "unknown": "step_trace"}[e["match"]], rupees(e["amount"]), to, e["proof"])
    for s in db.query("SELECT s.*, f.path AS file FROM subscribers s JOIN source_files f ON f.id = file_id WHERE s.case_id = %s AND address IS NOT NULL ORDER BY s.id LIMIT 2", case_id):
        f.put("step_address", s["address"], f"{s['name']}, {s['phone']}", [s])
    return _result("next_steps", f)


def _summary(case_id: int) -> _Facts:
    """Something from every kind of record. What is left out for length is counted, so nothing is missing without a word."""
    f, book, said = _Facts(), Book(case_id), set()

    def add(facts, labels: str = "", most: int = 99) -> None:
        for x in [x for x in facts if (not labels or x.label in labels.split()) and (x.label, x.value, x.about) not in said][:most]:
            said.add((x.label, x.value, x.about))
            f.append(replace(x, key=f"F{len(f) + 1}"))

    callers = db.query("SELECT subject, count(*) AS n FROM call WHERE case_id = %s GROUP BY 1 ORDER BY 2 DESC, 1", case_id)
    for r in callers[:3]:
        f.put("call_total", r["n"], r["subject"], db.query(f"{_CALLS} AND t.subject = %s ORDER BY t.at LIMIT 50", case_id, r["subject"]))
        add([replace(x, label="linked_calls", about=f"{r['subject']} – {x.about}") for x in top_contacts(case_id, subject=Item("P", r["subject"]), limit=1).facts[:1] if x.label == "calls_with"])
    f.put("more_callers", len(callers[3:]), "", [db.one(f"{_CALLS} AND t.subject = %s LIMIT 1", case_id, r["subject"]) for r in callers[3:53]])
    holders = db.query("SELECT s.*, p.path AS file FROM subscribers s JOIN source_files p ON p.id = file_id WHERE s.case_id = %s ORDER BY s.id", case_id)
    for s in holders[:5]:
        f.put("holder", s["name"], s["phone"], [s])
    f.put("more_holders", len(holders[5:]), "", holders[5:])
    links = connections(case_id).facts if len(f) or book.rows else []
    add(links, "shared_handset handset registered_account", 5)
    add(ip_sessions(case_id, limit=3).facts, "ip_session ip_used_by")
    held = sorted(book.accounts.items(), key=lambda x: (-len(x[1]), x[0]))
    for number, rows in held[:5]:
        f.put("statement", len(rows), number, rows)
    f.put("more_statements", len(held[5:]), "", [rows[0] for _, rows in held[5:]])
    start = next(iter(book.roots()), None)
    if start:
        t = trail(case_id, start["id"], book)
        for e in t["edges"][:3]:
            _put_edge(f, t, e)
        for a in sorted(t["act_first"], key=lambda a: a["possible"])[:3]:
            _put_balance(f, a)
    add(links, "also_in_case maybe_in_case", 5)
    add(call_patterns(case_id).facts, most=5)
    for number, rows in held:
        quick = [x for c in rows if c["credit"] and (out := book.is_rapid(c)) for x in (c, *out)]
        if quick and sum(x.label == "rapid" for x in f) < 5:
            f.put("rapid", number, "", quick)
    return f


def case_summary(case_id, **_):
    return _result("case_summary", _summary(case_id))


def draft_document(case_id, **_):
    return _result("draft_document", _summary(case_id))


def legal(case_id, *, lang="en", **_):
    """Each provision comes with the condition to check and a fact from this case. Without such a fact it is left out."""
    f, first = _Facts(), {}
    for search in (money_trail, calls_near_payments, connections, call_patterns, next_steps, case_summary):
        for x in search(case_id).facts:
            first.setdefault(x.label, x)
    l, act = ("en", "act") if lang == "en" else ("ta", "act_ta")
    for e in provisions(db.one("SELECT incident_date FROM cases WHERE id = %s", case_id)["incident_date"]):
        fact = next((first[k] for k in e["supported_by"] if k in first), None)
        if fact:
            value = message("provision", lang, title=e["title_" + l], when=e["when_" + l], fact=phrase(fact, lang))
            f.append(Fact(f"F{len(f) + 1}", "provision", value, fact.sources, f"{e[act]} {e['section']}"))
    return _result("legal", f)


def connect() -> None:
    """Give the assistant's tools the real records. Called once when the app starts."""
    for name, tool in REGISTRY.items():
        REGISTRY[name] = replace(tool, run=globals().get(name) or (lambda case_id, _name=name, **_: ToolResult(_name, [])))
