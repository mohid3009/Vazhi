"""Reads record files into rows. Files are only ever opened for reading.

Layouts differ between companies, so columns are found by their heading, wherever the
heading row is. A row that cannot be read is returned with a reason, never dropped.
"""
import csv
import io
import ipaddress
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from itertools import groupby
from pathlib import Path

import pdfplumber
import python_calamine

HEADER_SEARCH = 60

# record type -> field -> headings, in lower case without spaces or punctuation
HEADINGS = {
    "CDR": {
        "caller": "callingno callingnumber callingparty callingpartyno callingpartynumber callingpartytelephonenumber aparty apartyno apartynumber caller from",
        "target": "targetno targetnumber target msisdn mobileno mobilenumber subscribernumber",
        "called": "calledno callednumber calledparty calledpartyno calledpartynumber calledpartytelephonenumber bparty bpartyno bpartynumber othernumber otherparty dialednumber dialledno to",
        "at": "datetime dateandtime dateandtimeofcall calldatetime startdatetime callstarttime calldateandtime",
        "date": "date calldate startdate dateofcall", "time": "time calltime starttime timeofcall callinitiationtime",
        "duration": "duration dur durationsec durationsecs durationinseconds durationseconds callduration calldurationsec",
        "call_type": "calltype type servicetype typeofconnection typeofcall direction usagetype",
        "imei": "imei imeinumber imeino", "imsi": "imsi imsinumber imsino",
        "cell_id": "cellid firstcellid cgi firstcgi firstcgiid cell1 cellid1 firstcellglobalid",
        "tower": "towerlocation tower towername siteaddress sitelocation location celladdress firstcellidaddress btslocation toweraddress",
        "forwarded_to": "callforward callforwarding callfwdno forwardedto forwardednumber forwardedno callforwardedto divertedto"},
    "IPDR": {
        "subject": "msisdn mobileno mobilenumber phonenumber userid landlinemsisdnmdnleasedcircuitidforinternetaccess subscribernumber",
        "src_ip": "sourceip sourceipaddress privateip privateipaddress srcip", "src_port": "sourceport srcport privateport",
        "dst_ip": "destinationip destinationipaddress destip dstip", "dst_port": "destinationport destport dstport",
        "public_ip": "publicip publicipaddress natip natipaddress translatedip translatedipaddress",
        "public_port": "publicport natport translatedport",
        "at": "sessionstart starttime startdatetime sessionstarttime startdateandtime ipdrstarttime", "ended": "sessionend endtime enddatetime sessionendtime enddateandtime",
        "bytes": "datavolume totalvolume volume totaldata bytes totalbytes datausage datavolumebytes", "imei": "imei imeinumber"},
    "CAF": {
        "phone": "mobileno mobilenumber msisdn phonenumber telephonenumber phoneno subscribernumber mobile",
        "name": "name subscribername customername nameofsubscriber nameofcustomer",
        "relative": "fathername fathersname fatherspousename fatherhusbandname fathershusbandsname fathersspousename spousename fatherspouse",
        "dob": "dob dateofbirth", "address": "address localaddress permanentaddress subscriberaddress currentaddress",
        "id_type": "idtype idprooftype poitype typeofid idproof", "id_number": "idnumber idno idproofno idproofnumber poinumber",
        "iccid": "iccid simno simnumber simiccid sim", "imei": "imei imeiatactivation imeino",
        "activated": "activationdate dateofactivation doa activatedon simactivationdate", "operator": "operator serviceprovider tsp", "circle": "circle lsa servicearea"},
    "Bank Statement": {
        "at": "datetime transactiondatetime txndatetime dateandtime", "date": "date txndate transactiondate trandate postingdate postdate", "time": "time txntime transactiontime",
        "narration": "narration description particulars remarks transactiondetails transactionremarks transactionparticulars details",
        "debit": "debit withdrawal withdrawals withdrawalamt withdrawalamount withdrawalamtinr debitamount debitamt dr debitinr debitrs",
        "credit": "credit deposit deposits depositamt depositamount depositamtinr creditamount creditamt cr creditinr creditrs",
        "amount": "amount amountinr transactionamount txnamount amountrs", "sign": "drcr crdr debitcredit creditdebit dc cd type transactiontype txntype",
        "balance": "balance closingbalance runningbalance balanceinr availablebalance balancers balanceamount",
        "ref": "refno referenceno referencenumber chqrefno chequeno chqrefnumber utr utrno utrnumber refnochequeno upirefno rrn chqno transactionid",
        "mode": "mode channel transactionmode", "party": "counterparty beneficiary beneficiaryname payeename remitter party"},
}
HEADINGS = {t: {f: set(w.split()) for f, w in fs.items()} for t, fs in HEADINGS.items()}
NEEDED = {
    "CDR": lambda f: ("caller" in f or "target" in f) and "called" in f and ("at" in f or "date" in f),
    "IPDR": lambda f: "at" in f and bool(f & {"public_ip", "src_ip", "dst_ip"}),
    "CAF": lambda f: {"phone", "name"} <= f and bool(f & {"address", "activated", "relative", "id_number", "iccid"}),
    "Bank Statement": lambda f: "narration" in f and ("date" in f or "at" in f) and bool(f & {"debit", "credit", "amount"}),
}
RECORD_TYPES = [*HEADINGS, "Other"]


class Unreadable(Exception):
    """The message is shown to the officer, so it must not contain record contents."""


@dataclass
class Parsed:
    record_type: str
    rows: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)       # row_no, page, raw, reason
    warnings: list[str] = field(default_factory=list)
    accounts: list[dict] = field(default_factory=list)
    read: int = 0


# ---------- opening files ----------

def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v)) if abs(v) < 1e15 else f"{v:.5E}"       # Excel keeps 15 digits; the rest are lost
        return str(v)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S") if v.time() != time() else v.strftime("%Y-%m-%d")
    return str(v).strip()


def _csv_rows(data: bytes) -> list[tuple[int, None, list[str]]]:
    text = None
    for enc in (["utf-16"] if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "cp1252", "latin-1"]):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise Unreadable("The text in this file could not be read")
    head = text[:20000]
    sep = max(",;\t|", key=lambda s: sum(sorted((line.count(s) for line in head.splitlines()), reverse=True)[:20]))
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep)
    try:
        return [(reader.line_num, None, [c.strip() for c in r]) for r in reader]
    except csv.Error as e:
        raise Unreadable("The columns in this file could not be separated") from e


def _sheet_rows(path: Path) -> list[tuple[int, int | None, list[str]]]:
    """All worksheets. The "page" is the sheet number, left out for the first sheet."""
    try:
        book = python_calamine.CalamineWorkbook.from_filelike(io.BytesIO(path.read_bytes()))
        out = []
        for no, name in enumerate(book.sheet_names, 1):
            sheet = book.get_sheet_by_name(name)
            first = (sheet.start or (0, 0))[0]
            out += [(first + i, no if no > 1 else None, [_cell(c) for c in r]) for i, r in enumerate(sheet.to_python(skip_empty_area=True), 1)]
        return out
    except Exception as e:
        raise Unreadable("This Excel file is damaged or password protected") from e


def _pdf_rows(path: Path) -> list[tuple[int, int, list[str]]]:
    out = []
    try:
        with pdfplumber.open(io.BytesIO(path.read_bytes())) as pdf:
            for page_no, page in enumerate(pdf.pages, 1):
                tables = page.find_tables()
                boxes = [t.bbox for t in tables]
                loose = page.filter(lambda o: not any(b[0] <= o["x0"] <= b[2] and b[1] <= o["top"] <= b[3] for b in boxes)) if boxes else page
                lines = [[x] for x in (loose.extract_text() or "").splitlines()]
                grid = [[(c or "").replace("\n", " ").strip() for c in r] for t in tables for r in t.extract()]
                out += [(n, page_no, r) for n, r in enumerate([*lines, *grid], 1)]
    except Exception as e:
        raise Unreadable("This PDF is damaged or password protected") from e
    return out


def file_kind(path: Path) -> tuple[str, str, str]:
    """-> (kind, status, reason)"""
    ext = path.suffix.lower()
    with path.open("rb") as f:
        head = f.read(8)
    if path.stat().st_size == 0:
        return "unsupported", "unsupported", "The file is empty"
    if head.startswith(b"%PDF"):
        try:
            with pdfplumber.open(io.BytesIO(path.read_bytes())) as pdf:
                has_text = any(p.chars for p in pdf.pages[:5])
        except Exception:
            return "PDF", "unsupported", "This PDF is damaged or password protected"
        return ("native PDF", "ready", "") if has_text else ("scanned PDF", "needs OCR", "")
    if ext in (".xlsx", ".xls", ".xlsm"):
        return "XLSX/XLS", "ready", ""
    if ext in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"):
        return "image", "needs OCR", ""
    if ext == ".csv":
        return "CSV", "ready", ""
    if ext in (".txt", ".tsv"):
        return "text", "ready", ""
    return "unsupported", "unsupported", f"Files of type {ext or 'unknown'} are not supported"


def read_rows(path: Path, kind: str) -> list[tuple[int, int | None, list[str]]]:
    if kind == "native PDF":
        return _pdf_rows(path)
    return _sheet_rows(path) if kind == "XLSX/XLS" else _csv_rows(path.read_bytes())


# ---------- finding the heading row ----------

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _columns(cells: list[str], record_type: str) -> dict[str, int]:
    found: dict[str, int] = {}
    names = [_norm(re.sub(r"\(.*?\)", "", c)) or _norm(c) for c in cells]
    for exact in (True, False):
        for fname, words in HEADINGS[record_type].items():
            for i, n in enumerate(names):
                if fname in found or i in found.values() or not n:
                    continue
                if n in words if exact else any(len(w) >= 7 and n.startswith(w) for w in words):
                    found[fname] = i
    return found


def find_header(rows, types=tuple(HEADINGS)) -> tuple[str, int, dict[str, int]] | None:
    best = None
    for i, (_, _, cells) in enumerate(rows[:HEADER_SEARCH]):
        for t in types:
            cols = _columns(cells, t)
            if NEEDED[t](set(cols)) and (best is None or len(cols) > len(best[2])):
                best = (t, i, cols)
    return best


_CAF_LINE = re.compile(r"^\s*([A-Za-z /'’()]{2,40}?)\s*[:\-–]\s+(.+)$")


def _form(rows) -> dict[str, tuple[str, int, int | None]]:
    """A subscriber form written as "Name: value" lines."""
    out = {}
    for n, page, cells in rows:
        text = " : ".join(c for c in cells if c)
        m = _CAF_LINE.match(text)
        if m:
            f = next((f for f, words in HEADINGS["CAF"].items() if _norm(m[1]) in words), None)
            if f and f not in out:
                out[f] = (m[2].strip(" :"), n, page)
    return out


def _sheets(rows, kind: str) -> list[list]:
    return [list(g) for _, g in groupby(rows, key=lambda r: r[1])] if kind == "XLSX/XLS" else [rows]


def detect(path: Path, kind: str) -> str:
    try:
        return detect_rows(read_rows(path, kind), kind)
    except Unreadable:
        return "Other"


def detect_rows(rows, kind: str) -> str:
    for sheet in sorted(_sheets(rows, kind), key=len, reverse=True):
        if hit := find_header(sheet):
            return hit[0]
    return "CAF" if NEEDED["CAF"](set(_form(rows))) else "Other"


# ---------- reading single values ----------

_EXCEL_DAMAGE = re.compile(r"^\d(\.\d+)?E\+\d+$", re.I)


def phone(raw: str) -> tuple[str | None, str]:
    """-> (number, phone | service). Names such as AD-HDFCBK and short codes are service senders."""
    s = raw.strip()
    if not s or _EXCEL_DAMAGE.match(s):
        return None, "phone"
    if re.search(r"[A-Za-z]", s):
        return s.upper(), "service"
    d = re.sub(r"\D", "", s)
    d = re.sub(r"^(0091|91|0)(?=\d{10}$)", "", d)
    if not d:
        return None, "phone"
    return d, "phone" if len(d) >= 8 else "service"


def imei(raw: str) -> tuple[str | None, bool]:
    """-> (number, was it damaged by Excel)"""
    if _EXCEL_DAMAGE.match(raw.strip()):
        return None, True
    d = re.sub(r"\D", "", raw)
    return (d if 14 <= len(d) <= 16 and d.strip("0") else None), False


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def when(text: str) -> tuple[date | None, time | None]:
    """Day comes before month, as in Indian records."""
    d = t = None
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    try:
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        else:
            m = re.search(r"(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/. ,]+(\d{4}|\d{2})(?!\d)", text)
            if m:
                mon = int(m[2]) if m[2].isdigit() else _MONTHS[m[2][:3].lower()]
                d = date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), mon, int(m[1]))
        rest = text[m.end():] if m else text
        c = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*([AaPp][Mm])?", rest)
        if c:
            h = int(c[1])
            if c[4]:
                h = h % 12 + (12 if c[4].lower() == "pm" else 0)
            t = time(h, int(c[2]), int(c[3] or 0))
    except (ValueError, KeyError):
        return None, None
    return d, t


def money(raw: str) -> Decimal | None:
    s = re.sub(r"(?i)rs\.?|inr|cr\.?$|dr\.?$|[₹,\s]", "", raw.strip())
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return Decimal(s) if s and s != "-" else None
    except InvalidOperation:
        return None


def seconds(raw: str) -> int | None:
    parts = raw.split(":")
    try:
        return sum(int(float(p)) * 60 ** i for i, p in enumerate(reversed(parts))) if raw.strip() else None
    except ValueError:
        return None


# ---------- the four record types ----------

class _Row:
    def __init__(self, n, page, cells, cols):
        self.n, self.page, self.cells, self.cols = n, page, cells, cols

    def __getitem__(self, f: str) -> str:
        i = self.cols.get(f)
        return self.cells[i].strip() if i is not None and i < len(self.cells) else ""

    @property
    def raw(self) -> str:
        return " | ".join(self.cells)

    def when(self):
        return when(self["at"]) if self["at"] else when(f"{self['date']} {self['time']}")

    def base(self) -> dict:
        return {"row_no": self.n, "page": self.page, "raw": self.raw}


def _above(rows, at: int) -> str:
    return "\n".join(" ".join(c for c in cells if c) for _, _, cells in rows[:at])


def _parse_cdr(rows, above: str, out: Parsed) -> None:
    m = re.search(r"(?:msisdn|mobile|number|cdr|target)\D{0,30}?(?:\+?91|0)?(\d{10})(?!\d)", above, re.I)
    subject = m[1] if m else None
    if not subject and "caller" in (rows[0].cols if rows else {}):
        seen = Counter(p for r in rows for p in (phone(r["caller"])[0], phone(r["called"])[0]) if p)
        subject = seen.most_common(1)[0][0] if seen else None
        if subject:
            out.warnings.append("The file does not say whose call record it is. The most frequent number was used.")
    damaged = 0
    timed = any(r.when()[1] for r in rows)
    for r in rows:
        first, second, caller = phone(r["target"] or r["caller"]), phone(r["called"]), phone(r["caller"])
        d, t = r.when()
        if timed and not t and re.fullmatch(r"\d{4}-\d\d-\d\d", r["at"]):
            t = time()          # Excel shows exactly midnight as a date only
        kind = r["call_type"].lower()
        if not first[0] or not second[0]:
            out.rejected.append({**r.base(), "reason": "A phone number is missing or damaged"})
            continue
        if not d or t is None:
            out.rejected.append({**r.base(), "reason": "The date or time could not be read"})
            continue
        incoming = bool(re.search(r"\b(in|inc|incoming|mt|mtc|terminating|smt|sms[-_ ]?mt|a_in|call_in)\b|incoming", kind.replace("-", " ")))
        if r["target"] and caller[0]:           # target, caller and called are all given
            who, (other, direction) = first, (caller, "in") if second[0] == first[0] else (second, "out")
            if first[0] not in (caller[0], second[0]):
                out.rejected.append({**r.base(), "reason": "Neither number is the one this record is about"})
                continue
        elif r["target"] or not subject or subject == first[0]:
            who, other, direction = first, second, "in" if incoming else "out"
        elif subject == second[0]:
            who, other, direction = second, first, "in"
        else:
            out.rejected.append({**r.base(), "reason": "Neither number is the one this record is about"})
            continue
        fwd = phone(r["forwarded_to"])[0]
        if fwd or re.search(r"forward|divert|\bcf\w?\b", kind):
            direction = "forward"
        number, bad = imei(r["imei"])
        damaged += bad
        out.rows.append({**r.base(), "subject": who[0], "other": other[0], "other_kind": other[1], "direction": direction,
                         "at": datetime.combine(d, t), "duration": seconds(r["duration"]), "call_type": r["call_type"] or None,
                         "imei": number, "imsi": re.sub(r"\D", "", r["imsi"]) or None, "cell_id": r["cell_id"] or None,
                         "tower": r["tower"] or None, "forwarded_to": fwd})
    if damaged:
        out.warnings.append(f"{damaged} handset numbers were damaged by Excel and left empty. Ask for the original file.")


def _port(raw: str) -> int | None:
    return int(raw) if raw.isdigit() and int(raw) < 65536 else None


def _ip(raw: str) -> str | None:
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return None


def _parse_ipdr(rows, above: str, out: Parsed) -> None:
    m = re.search(r"(?:msisdn|mobile|number|user)\D{0,30}?(?:\+?91|0)?(\d{10})(?!\d)", above, re.I)
    for r in rows:
        (d, t), (d2, t2) = when(r["at"]), when(r["ended"])
        ips = {k: _ip(r[k]) for k in ("src_ip", "dst_ip", "public_ip")}
        if not d or not t:
            out.rejected.append({**r.base(), "reason": "The session start could not be read"})
        elif not any(ips.values()):
            out.rejected.append({**r.base(), "reason": "No IP address could be read"})
        else:
            size = money(r["bytes"])
            out.rows.append({**r.base(), **ips, "subject": phone(r["subject"])[0] or (m[1] if m else None),
                             "src_port": _port(r["src_port"]), "dst_port": _port(r["dst_port"]), "public_port": _port(r["public_port"]),
                             "started": datetime.combine(d, t), "ended": datetime.combine(d2 or d, t2) if t2 else None,
                             "bytes": int(size) if size is not None else None, "imei": imei(r["imei"])[0]})


_CAF_FIELDS = ("relative", "dob", "address", "id_type", "id_number", "iccid", "activated", "operator", "circle")


def _parse_caf(rows, above: str, out: Parsed) -> None:
    for r in rows:
        number, _ = phone(r["phone"])
        if not number or not r["name"]:
            out.rejected.append({**r.base(), "reason": "The name or phone number is missing"})
            continue
        out.rows.append({**r.base(), "phone": number, "name": r["name"], "imei": imei(r["imei"])[0], **{f: r[f] or None for f in _CAF_FIELDS}})


_MODES = ["UPI", "IMPS", "NEFT", "RTGS", "ATM", "CASH", "CHQ", "CHEQUE", "POS", "ECOM", "INTEREST", "CHARGES"]


# A description with one of these is not a person: "SALARY CREDIT", "FIXED DEPOSIT CLOSED". As a name it would make
# ordinary questions about an "account" or a "deposit" look like questions about someone.
_NOT_A_NAME = set("ACCOUNT ACCOUNTS BANK BALANCE BILL BRANCH CASH CHARGE CHARGES CHEQUE CREDIT DEBIT DEPOSIT DEPOSITS EMI EXCHANGE FEE FEES INTEREST LOAN OPENING OUT PAID PAYMENT PURCHASE RECEIVED RECHARGE REFUND REVERSAL SALARY SENT TAX TRANSFER WITHDRAWAL".split())


def _reference(raw: str) -> str | None:
    """A usable bank reference. "N/A", numbers damaged by Excel and very short ones would match unrelated payments."""
    s = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    return s.lstrip("0") if len(s) >= 6 and re.search(r"[1-9]", s) and not _EXCEL_DAMAGE.match(raw.strip()) else None


def _read_narration(text: str, given_ref: str) -> dict:
    up = text.upper()
    mode = next((m for m in _MODES if re.search(rf"(?<![A-Z]){m}(?![A-Z])", up)), None)
    mode = {"CHQ": "CHEQUE", "ECOM": "POS"}.get(mode, mode)
    ref = _reference(given_ref)
    if not ref:
        m = re.search(r"(?<!\d)(\d{12})(?!\d)", up) if mode in ("UPI", "IMPS") else re.search(r"\b([A-Z]{4}[A-Z0-9]{8,18}|[A-Z]{1,3}\d{12,18})\b", up) if mode in ("NEFT", "RTGS") else None
        ref = m[1] if m and re.search(r"\d", m[1]) else None
    m = re.search(r"[\w.\-]{2,}@[A-Za-z]{2,}", text)
    target = m[0].lower() if m else None
    if not target:
        # Only a number after an account word. Any other long number is more likely a bank reference.
        m = re.search(r"(?<![A-Z])(?:A/?C|ACCT|ACCOUNT)[\s:./NO-]*([X*]{2,}\d{3,6}|\d{9,18})(?!\d)", up) or re.search(r"\b(?:TO|FROM)[\s:]+([X*]{2,}\d{3,6}|\d{11,18})(?!\d)", up)
        target = m[1].replace("*", "X") if m and m[1].lstrip("0") != ref else None
    parts = [p.strip() for p in re.split(r"[/|]| - ", text)]
    skip = set(_MODES) | {"DR", "CR", "TO", "FROM", "TRANSFER", "PAYMENT", "SBIN", "HDFC", "ICIC", "WDL", "P2A", "P2M"}
    party = next((p for p in parts if re.fullmatch(r"[A-Za-z][A-Za-z .&']{2,60}", p) and not set(p.upper().split()) <= skip and not set(p.upper().split()) & _NOT_A_NAME), None)
    return {"mode": mode, "ref": ref, "party_account": target, "party": party}


_OUT = set("dr debit debited w wd wdl withdrawal withdrawals withdrawn".split())
_IN = set("cr c credit credited deposit deposits deposited".split())


def _signs(rows) -> list[str | None]:
    """"out", "in" or None for each row's single amount column. Never guessed: a wrong side reverses the evidence."""
    words = [set(re.findall(r"[a-z]+", f"{r['sign']} {r['amount']}".lower())) for r in rows]
    used = set().union(*words)
    d = {"d"} & used
    d_out, d_in = (d if "c" in used else set()), (d if "w" in used and "c" not in used else set())      # D/C is debit/credit, D/W is deposit/withdrawal
    minus = [(money(r["amount"]) or 0) < 0 for r in rows]
    out = []
    for w, below in zip(words, minus):
        went, came = bool(w & (_OUT | d_out)), bool(w & (_IN | d_in))
        if not went and not came and any(minus):        # a column of plus and minus amounts
            went, came = below, not below
        out.append("out" if went and not came else "in" if came and not went and not below else None)
    return out


def _parse_bank(rows, above: str, out: Parsed) -> None:
    def find(pattern):
        m = re.search(pattern, above, re.I | re.M)
        return m[1].strip() if m else None
    number = find(r"a(?:/c|cc(?:oun)?t)\s*(?:no|number|num)?\.?\s*[:\-]*\s*([\dX*]{6,18})\b")
    if not number:
        raise Unreadable("The statement does not show its account number")
    if _EXCEL_DAMAGE.search(above) or "E+" in number:
        raise Unreadable("The account number was damaged by Excel")
    holder = find(r"(?:account holder(?: name)?|holder name|customer name|account name|^name)\s*[:\-]*\s*([^\n]+?)(?:\s{2,}|$)")
    own_phone = find(r"(?:mobile|phone|registered mobile)[^\d\n]{0,20}((?:\+?91[- ]?)?\d{10})\b")
    signs, before = _signs(rows), len(out.rows)
    for r, sign in zip(rows, signs):
        d, t = r.when()
        debit, credit = money(r["debit"]), money(r["credit"])
        amount = money(r["amount"]) if debit is None and credit is None else None
        if amount and d and not sign:
            out.rejected.append({**r.base(), "reason": "It is not clear whether this money came in or out"})
            continue
        if amount:
            debit, credit = (abs(amount), None) if sign == "out" else (None, abs(amount))
        debit, credit = debit or None, credit or None
        if not d:
            if any(r.cells):
                out.rejected.append({**r.base(), "reason": "No readable date (often a heading, total or opening balance line)"})
        elif (debit is None) == (credit is None):
            out.rejected.append({**r.base(), "reason": "The amount could not be read"})
        else:
            info = _read_narration(r["narration"], r["ref"])
            balance = money(r["balance"])
            if balance is not None and re.search(r"dr\.?$", r["balance"].strip(), re.I):
                balance = -balance
            out.rows.append({**r.base(), "account": number, "date": d, "time": t, "narration": r["narration"], "debit": debit, "credit": credit,
                             "balance": balance, **info, "mode": r["mode"].upper() or info["mode"], "party": r["party"] or info["party"]})

    def breaks(seq):
        return [b for a, b in zip(seq, seq[1:]) if None not in (a["balance"], b["balance"])
                and a["balance"] + (b["credit"] or 0) - (b["debit"] or 0) != b["balance"]]
    mine = out.rows[before:]
    if len(mine) > 1:
        now, then = len(breaks(mine)), len(breaks(mine[::-1]))
        if then < now or (then == now and mine[0]["date"] > mine[-1]["date"]):
            mine.reverse()
            out.warnings.append("This statement lists the newest entry first. It was put in time order.")
    wrong = breaks(mine)
    if wrong:
        out.warnings.append(f"The balance does not add up at {len(wrong)} rows, first at row {wrong[0]['row_no']}. A row may be missing.")
    if mine and not any(r["time"] for r in mine):
        out.warnings.append("This statement gives dates without times, so matching is less certain.")
    for i, r in enumerate(mine, before):
        r["seq"] = i
    out.rows[before:] = mine
    days = [r["date"] for r in mine]
    out.accounts.append({"number": number, "bank": find(r"^\s*(.*\bbank\b[^\n:]*)$"), "holder": holder, "phone": phone(own_phone or "")[0],
                         "starts": min(days, default=None), "ends": max(days, default=None), "row_no": 1, "page": rows[0].page if rows else None, "raw": above})


_PARSERS = {"CDR": _parse_cdr, "IPDR": _parse_ipdr, "CAF": _parse_caf, "Bank Statement": _parse_bank}


def parse(path: Path, kind: str, record_type: str, rows=None) -> Parsed:
    """rows: given for a scanned paper, whose text is not in the file itself."""
    if record_type not in _PARSERS:
        raise Unreadable("This record type is not imported")
    out, first_above, found = Parsed(record_type), "", False
    sheets = _sheets(rows if rows is not None else read_rows(path, kind), kind)
    for rows in sheets:
        hit = find_header(rows, (record_type,))
        if hit:
            _, at, cols = hit
            heading = [c.lower() for c in rows[at][2]]
            body = [_Row(n, p, cells, cols) for n, p, cells in rows[at + 1:] if any(cells) and [c.lower() for c in cells] != heading]     # PDFs repeat it
            if kind in ("native PDF", "scanned PDF", "image"):
                body = [r for r in body if len(r.cells) > 1]
            above = _above(rows, at)
        elif record_type == "CAF" and NEEDED["CAF"](set(form := _form(rows))):
            names = list(form)
            n, page = form["name"][1:]
            body, above = [_Row(n, page, [form[f][0] for f in names], {f: i for i, f in enumerate(names)})], ""
        else:
            if len(sheets) > 1 and any(any(c) for _, _, c in rows):
                out.warnings.append(f"Sheet {rows[0][1] or 1} was not read, because it has no {record_type} heading row.")
            continue
        found = True
        first_above = first_above or above          # a long record continues on the next sheet, without the lines at the top
        out.read += len(body)
        _PARSERS[record_type](body, above or first_above, out)
    if not found:
        raise Unreadable(f"No {record_type} heading row was found")
    return out
