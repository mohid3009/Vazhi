"""Turns a question into one tool call. The model picks from fixed choices only."""
import json
import re
from dataclasses import dataclass, replace

from app.ai.text import Tagged
from app.ai.tools import REGISTRY, Item

PERIODS = ["all", "today", "last_7_days", "this_month", "last_month"]
RECENT_TURNS = 4

# Law is discussed only when the officer asks (FR-10.1), whatever the model picks.
LEGAL_WORDS = re.compile(
    r"\b(laws?|legal(ly)?|sections?|acts?|bnss?|bsa|ipc|crpc|pmla|trai|provisions?|offences?|satt?am|satta|pirivu)\b|சட்ட|பிரிவு", re.I)
_MONEY = re.compile(r"\b(?:money|pa?nam|kaa?su)\b|பண[ம்த]|காசு", re.I)
_TAGS = re.compile(r"\b[PAINMDH]\d+\b")

SYSTEM = """You pick one tool for a police officer's question about case records. Reply with one line only. Never answer the question.
Questions may be in English, Tamil, or Tamil typed in English letters with spelling mistakes.
Tags stand for real values: P phone, A account, I handset IMEI, N IP address, M amount, D date, H person.

Tools:
""" + "\n".join(f"- {t.name}: {t.description}" for t in REGISTRY.values()) + """

The line holds five words, in this order:
- tool: a name from above.
- subject: the tag asked about. "same" if they mean the item from an earlier question. "none" if no item is given.
- other: a second tag, only when two items are compared. Otherwise "none".
- period: the time asked about. "all" if no time is given.
- limit: how many results they want. 10 if not stated.

Examples:
Who did P1 call the most? -> "top_contacts P1 none all 10"
Who is P1? -> "number_profile P1 none all 10"
A1 ku vandha panam enga pochu? -> "money_trail A1 none all 10"
அதே எண் கடந்த மாதம் யாரை அழைத்தது? -> "top_contacts same none last_month 10"
P1 pathi muzhu details venum -> "number_profile P1 none all 10"
P1 kum P2 kum nadula pechu irundhucha? -> "calls_between P1 P2 all 10"
kaasu anuppuradhuku konjam munnadi yaar kitta pesinaanga? -> "calls_near_payments none none all 10"
adhe aal yaar kitta adhigama pesuran? -> "top_contacts same none all 10"
andha kaasu yaar kitta poi sendhuchu? -> "money_trail same none all 10"
Was P1 ever near Salem? -> "locations P1 none all 10"
What did P1 and P2 talk about? -> "unsupported none none all 10"
Is he guilty? -> "unsupported none none all 10"
Translate this song for me -> "unsupported none none all 10"
"""


@dataclass(frozen=True)
class Route:
    tool: str
    subject: str | None
    other: str | None
    period: str
    limit: int


@dataclass(frozen=True)
class Turn:
    question_tagged: str
    route: Route
    subject: Item | None        # the real item this turn was about; what "same" means next time


CLARIFY = Route("clarify", None, None, "all", 10)


def last_subject(recent: list[Turn]) -> Item | None:
    return next((t.subject for t in reversed(recent) if t.subject), None)


def _pattern(items: list[str], periods: list[str]) -> str:
    choices = [list(REGISTRY), items, items, periods, ["[1-9]", "[1-4][0-9]", "50"]]
    return " ".join(f"({'|'.join(c)})" for c in choices)


def _choices(q: Tagged, recent: list[Turn]) -> tuple[list[str], list[str]]:
    items = [*q.values, *(["same"] if last_subject(recent) else []), "none"]
    return items, PERIODS + (["dates_in_question"] if any(t[0] == "D" for t in q.values) else [])


def route_schema(q: Tagged, recent: list[Turn]) -> dict:
    """One short line, not an object: nearly all the waiting time is the model typing its reply."""
    return {"type": "string", "pattern": f"^{_pattern(*_choices(q, recent))}$"}


def _parse(raw: str, q: Tagged, recent: list[Turn]) -> Route | None:
    """The model is asked to follow the pattern, but its reply is still checked here."""
    items, periods = _choices(q, recent)
    try:
        # "same" with no earlier item is understood, not malformed: ask() then asks which one.
        m = re.fullmatch(_pattern([*items, "same"], periods), json.loads(raw))
    except (ValueError, TypeError):
        return None
    if not m:
        return None
    none = lambda v: None if v == "none" else v
    return Route(m[1], none(m[2]), none(m[3]), m[4], int(m[5]))


def route(q: Tagged, recent: list[Turn], model) -> Route:
    schema = route_schema(q, recent)
    history = "".join(f"Earlier: {_TAGS.sub('it', t.question_tagged)[:200]} -> {t.route.tool}\n" for t in recent[-RECENT_TURNS:])
    for _ in range(2):
        r = _parse(model.complete(SYSTEM, f"{history}Question: {q.text}", schema, 80), q, recent)
        if r:
            if r.tool == "legal" and not LEGAL_WORDS.search(q.text):
                return CLARIFY
            if r.tool == "locations" and not (r.subject or "")[:1] in ("P", "H") and _MONEY.search(q.text):
                return replace(r, tool="money_trail")           # "panam enga pochu": where the money went, not where a phone was
            if r.tool == "number_profile" and (r.subject or "")[:1] == "I":
                return replace(r, tool="connections")           # a handset has no phone profile, only links
            return r
    return CLARIFY
