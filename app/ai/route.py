"""Turns a question into one tool call. The model picks from fixed choices only."""
import json
import re
from dataclasses import dataclass

from app.ai.text import Tagged
from app.ai.tools import REGISTRY, Item

PERIODS = ["all", "today", "last_7_days", "this_month", "last_month"]
RECENT_TURNS = 4

# Law is discussed only when the officer asks (FR-10.1), whatever the model picks.
LEGAL_WORDS = re.compile(
    r"\b(laws?|legal(ly)?|sections?|acts?|bnss?|bsa|ipc|crpc|pmla|trai|provisions?|offences?|satt?am|satta|pirivu)\b|சட்ட|பிரிவு", re.I)
_TAGS = re.compile(r"\b[PAINMDH]\d+\b")

SYSTEM = """You pick one tool for a police officer's question about case records. Reply with JSON only. Never answer the question.
Questions may be in English, Tamil, or Tamil typed in English letters with spelling mistakes.
Tags stand for real values: P phone, A account, I handset IMEI, N IP address, M amount, D date, H person.

Tools:
""" + "\n".join(f"- {t.name}: {t.description}" for t in REGISTRY.values()) + """

Fields:
- subject: the tag asked about. "same" if they mean the item from an earlier question. "none" if no item is given.
- other: a second tag, only when two items are compared. Otherwise "none".
- period: the time asked about. "all" if no time is given.
- limit: how many results they want. 10 if not stated.

Examples:
Who did P1 call the most? -> {"tool":"top_contacts","subject":"P1","other":"none","period":"all","limit":10}
A1 ku vandha panam enga pochu? -> {"tool":"money_trail","subject":"A1","other":"none","period":"all","limit":10}
அதே எண் கடந்த மாதம் யாரை அழைத்தது? -> {"tool":"top_contacts","subject":"same","other":"none","period":"last_month","limit":10}
Is he guilty? -> {"tool":"unsupported","subject":"none","other":"none","period":"all","limit":10}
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


def route_schema(q: Tagged, recent: list[Turn]) -> dict:
    items = [t for t in q.values] + (["same"] if last_subject(recent) else []) + ["none"]
    periods = PERIODS + (["dates_in_question"] if any(t[0] == "D" for t in q.values) else [])
    props = {
        "tool": {"type": "string", "enum": list(REGISTRY)},
        "subject": {"type": "string", "enum": items},
        "other": {"type": "string", "enum": items},
        "period": {"type": "string", "enum": periods},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50},
    }
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _parse(raw: str, schema: dict) -> Route | None:
    """The model is asked to follow the schema, but its reply is still checked here."""
    try:
        o = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(o, dict):
        return None
    for name, rule in schema["properties"].items():
        # "same" with no earlier item is understood, not malformed: ask() then asks which one.
        if "enum" in rule and o.get(name) not in rule["enum"] and not (name in ("subject", "other") and o.get(name) == "same"):
            return None
    limit = o.get("limit")
    if type(limit) is not int or not 1 <= limit <= 50:
        return None
    none = lambda v: None if v == "none" else v
    return Route(o["tool"], none(o["subject"]), none(o["other"]), o["period"], limit)


def route(q: Tagged, recent: list[Turn], model) -> Route:
    schema = route_schema(q, recent)
    history = "".join(f"Earlier: {_TAGS.sub('it', t.question_tagged)[:200]} -> {t.route.tool}\n" for t in recent[-RECENT_TURNS:])
    for _ in range(2):
        r = _parse(model.complete(SYSTEM, f"{history}Question: {q.text}", schema, 80), schema)
        if r:
            return CLARIFY if r.tool == "legal" and not LEGAL_WORDS.search(q.text) else r
    return CLARIFY
