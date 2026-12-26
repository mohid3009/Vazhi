"""Works out which document a typed request is for: "generate notice to Airtel".

It picks the template, who it goes to, the number it is about and the dates. Nothing is written here.
The officer sees every detail in a form first, unless the records already answer all of them.
"""
import re

from app import db, docs
from app.ai.text import Tagged
from app.ai.tools import Item, MissingArgument

_NOUN = r"(?:letters?|notices?|reports?|e-?mails?|kadi[dt]h?am|arikkai|கடித\w*|நோட்டீஸ்?\w*|அறிக்கை\w*|மின்னஞ்சல\w*|ஈமெயில்?\w*)(?![a-z])"
# English puts the verb first, Tamil puts it last.
_ASKED = re.compile(
    rf"\b(?:generate|create|draft|write|prepare|make|compose)\b.{{0,80}}?\b{_NOUN}"
    rf"|{_NOUN}.{{0,60}}?(?:\b(?:e[zl]h?u[dt]h\w*|(?:ready|create|draft|generate|prepare|type)\s+(?:pann?\w*|sei\w*)|t[h]?ayar\w*|uruvaak\w*|ko?du(?:nga)?\b|venum\b)|எழுத|எழுது|தயார|உருவாக்க|வேண்டும்|கொடு)", re.I | re.S)
_KINDS = {
    "email": re.compile(r"\be-?mails?\b|மின்னஞ்சல|ஈமெயில", re.I),
    "report": re.compile(r"\breports?\b|\barikkai\b|அறிக்கை", re.I),
    "letter": re.compile(r"\b(?:letters?|notices?|kadi[dt]h?am)\b|கடித|நோட்டீஸ", re.I),
}
_OPERATORS = {"Airtel": r"\bairtel\b|ஏர்டெல்", "Jio": r"\bjio\b|ஜியோ", "Vodafone Idea": r"\b(?:vodafone|vi)\b|வோடபோன்", "BSNL": r"\bbsnl\b|பிஎஸ்என்எல்", "MTNL": r"\bmtnl\b"}
_BANKS = {
    "State Bank of India": r"\bsbi\b|\bstate bank\b", "HDFC Bank": r"\bhdfc\b", "ICICI Bank": r"\bicici\b", "Axis Bank": r"\baxis\b", "Canara Bank": r"\bcanara\b", "Indian Bank": r"\bindian bank\b",
    "Indian Overseas Bank": r"\biob\b|\bindian overseas\b", "Punjab National Bank": r"\bpnb\b|\bpunjab national\b", "Kotak Mahindra Bank": r"\bkotak\b", "Union Bank of India": r"\bunion bank\b", "Bank of Baroda": r"\bbank of baroda\b",
}
_TELECOM_WORDS = re.compile(r"\b(?:telecom|operator|service provider|tsp)\b|தொலைத்தொடர்பு", re.I)
_BANK_WORDS = re.compile(r"\bbank\w*\b|வங்கி", re.I)
_LANGUAGE = (("ta", re.compile(r"\b(?:in tamil|tamil\s*la|tamizh\s*la)\b|தமிழில்", re.I)), ("en", re.compile(r"\b(?:in english|english\s*la)\b|ஆங்கிலத்தில்", re.I)))
_NEEDS = {"phone": {"phone_number", "phone", "mobile_number"}, "account": {"account_number", "account"}}


def asked(question: str) -> bool:
    return bool(_ASKED.search(question))


def _named(question: str, known: dict[str, str], in_case: list[str]) -> str | None:
    """A company in the question. Its name in this case's records wins over our own list."""
    for name in in_case:
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", question, re.I):
            return name
    return next((name for name, pattern in known.items() if re.search(pattern, question, re.I)), None)


def _choose(question: str, templates: list[dict], to: str | None, lang: str) -> dict:
    kind = next((k for k, p in _KINDS.items() if p.search(question)), None)
    words = set(re.findall(r"\w{4,}", question.lower())) - {"letter", "notice", "report", "email", "bank", "telecom", "operator", "case", "tamil", "english", "வழக்கு", "அறிக்கை"}

    def score(t: dict) -> int:
        goes_to = "telecom" if "operator" in t["fields"] else "bank" if t["fields"] & {"bank_name", "bank"} else None
        s = 4 * (t["kind"] == kind) + 2 * (t["lang"] == lang) + (t["owner"] is not None)
        s += 6 * len(words & set(re.findall(r"\w{4,}", t["name"].lower())))       # the officer's own name for it
        return s + (0 if not to or not goes_to and t["owner"] else 5 if goes_to == to else -10)
    return max(templates, key=score)


def plan(case_id: int, user_id: int, question: str, q: Tagged, lang: str, earlier: Item | None, dates: tuple | None) -> dict:
    """-> template, subject and values for the form. Raises MissingArgument if the request cannot be read safely."""
    for wanted, pattern in _LANGUAGE:
        if pattern.search(question):
            lang = wanted
    operators = [r["n"] for r in db.query("SELECT DISTINCT operator AS n FROM subscribers WHERE case_id = %s AND operator IS NOT NULL", case_id)]
    banks = [r["n"] for r in db.query("SELECT DISTINCT bank AS n FROM accounts WHERE case_id = %s AND bank IS NOT NULL", case_id)]
    operator, bank = _named(question, _OPERATORS, operators), _named(question, _BANKS, banks)
    to = "telecom" if operator or _TELECOM_WORDS.search(question) else "bank" if bank or _BANK_WORDS.search(question) else None
    templates = db.query("SELECT id, owner, name, kind, lang, filename, content FROM templates WHERE owner = %s OR owner IS NULL ORDER BY owner NULLS LAST, id", user_id)
    templates = [{**t, "fields": set(docs.fields(t["filename"], bytes(t["content"])))} for t in templates]
    t = _choose(question, templates, to, lang)
    takes = [k for k, names in _NEEDS.items() if names & t["fields"]]

    typed = [Item(tag[0], v) for tag, v in q.values.items() if tag[0] in "PAH"]
    if len(typed) > 1 or any(tag[0] in "MIN" for tag in q.values):
        raise MissingArgument("not_used")
    if q.hours or any(tag[0] == "D" for tag in q.values) and not t["fields"] & {"from_date", "to_date"}:
        raise MissingArgument("cannot_limit")
    if typed and not takes:
        raise MissingArgument("whole_case")
    subject, sure = None, True
    if typed:
        subject = _subject(case_id, typed[0], takes)
    elif takes:
        sure = False            # our own guess, so the officer always sees it before anything is made
        if earlier and earlier.kind in "PA" and {"P": "phone", "A": "account"}[earlier.kind] in takes:
            subject = _subject(case_id, earlier, takes)
        elif operator:
            theirs = db.query("SELECT DISTINCT phone FROM subscribers WHERE case_id = %s AND upper(operator) = upper(%s)", case_id, operator)
            subject = {"kind": "phone", "value": theirs[0]["phone"]} if len(theirs) == 1 else None
    values = {k: v for k, v in (("operator", operator), ("bank_name", bank), ("bank", bank)) if v and k in t["fields"]}
    if dates:
        values |= {k: f"{d:%d/%m/%Y}" for k, d in zip(("from_date", "to_date"), dates) if k in t["fields"]}
    return {"template_id": t["id"], "kind": t["kind"], "subject": subject, "values": values, "sure": sure and asked(question)}


def _subject(case_id: int, item: Item, takes: list[str]) -> dict:
    if item.kind == "H":
        table, column, name = ("subscribers", "phone", "name") if "phone" in takes else ("accounts", "number", "holder")
        found = db.query(f"SELECT DISTINCT {column} AS v FROM {table} WHERE case_id = %s AND upper({name}) = upper(%s)", case_id, item.value)
        if len(found) != 1:
            raise MissingArgument("which_phone" if len(found) > 1 and "phone" in takes else "which")
        return {"kind": takes[0], "value": found[0]["v"]}
    return {"kind": {"P": "phone", "A": "account"}[item.kind], "value": item.value}
