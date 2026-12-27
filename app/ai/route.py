"""Turns a question into one tool call. The model picks from fixed choices only."""
import json
import re
from dataclasses import dataclass, replace

from app.ai.tanglish import in_english, plain_tool
from app.ai.text import Tagged, detect_language
from app.ai.tools import REGISTRY, Item

PERIODS = ["all", "today", "last_7_days", "this_month", "last_month"]
RECENT_TURNS = 4

# Law is discussed only when the officer asks (FR-10.1), whatever the model picks.
LEGAL_WORDS = re.compile(
    r"\b(laws?|legal(ly)?|sections?|acts?|bnss?|bsa|ipc|crpc|pmla|trai|provisions?|offences?|satt?am|satta|satt?ath\w+|pirivu)\b|சட்ட|பிரிவு", re.I)
_MONEY = re.compile(r"\b(?:money|pa?nam|kaa?su)\b|பண[ம்த]|காசு", re.I)
# The time asked about, when it is said in plain words. Reading it here is more reliable than asking a small model.
_WHEN = {
    "last_month": re.compile(r"\b(?:last|previous|pona|kadandha|kadantha) (?:month|maa?sam|maadham)\b|(?:கடந்த|போன|சென்ற) மா[தச]", re.I),
    "this_month": re.compile(r"\b(?:this|indha|intha) (?:month|maa?sam|maadham)\b|(?:இந்த|நடப்பு) மா[தச]", re.I),
    "today": re.compile(r"\b(?:today|inn?ai?kk?u|indru)\b|இன்று|இன்னைக்கு|இன்றைய", re.I),
}
_TIME_WORD = re.compile(r"\b(?:to-?day|yesterday|days?|weeks?|months?|recent(?:ly)?|lately|inn?ai?kk?u|indru|nett?r?u|naa?l|vaa?ram|maa?sam|maadham)|"
                        r"இன்று|இன்றைய|இன்னைக்கு|நேற்று|நாள்|நாட்கள|வார|மா[தச]|சமீப", re.I)
_WHERE = re.compile(r"\bwhere\b|\benga(?:e|ey)?\b|எங்க[ேு]|எங்கெ", re.I)
_WITH = re.compile(r"\b(?:with|between|kooda|kitta|naduv\w*|nadul\w*)\b|உடன்|இடைய|இடையில்", re.I)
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
P1 யாருடையது? -> "number_profile P1 none all 10"
P1 எப்போதெல்லாம் அழைப்புகள் செய்தது? -> "call_activity P1 none all 10"
P1, P2 இருவரும் தொடர்பில் இருந்தார்களா? -> "calls_between P1 P2 all 10"
A1 க்கு யாரெல்லாம் பணம் போட்டார்கள்? -> "find_transactions A1 none all 10"
திருடிய பணம் யாருக்குப் போனது? -> "money_trail none none all 10"
I1 இல் எந்த எண்கள் இருந்தன? -> "connections I1 none all 10"
H1 மற்ற வழக்குகளிலும் இருக்கிறாரா? -> "connections H1 none all 10"
P1 matha case layum iruka? -> "connections P1 none all 10"
P1 எந்த ஊரில் இருந்தது? -> "locations P1 none all 10"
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


def warm(model) -> None:
    """Reads the instructions once, so the first question does not wait for that."""
    model.start()
    model.complete(SYSTEM, "Question: hello", None, 1)


def _settle(r: Route, q: Tagged, recent: list[Turn], english: str) -> Route:
    """Tamil typed in English letters: what the words plainly say goes before the model's pick."""
    typed, last = [t for t in q.values if t[0] != "D"], last_subject(recent)
    back = not typed and last and re.search(r"\b(?:that|there|same|he|she|they|to that|to him)\b", english)
    tool = plain_tool(english, "".join(t[0] for t in typed) or (last.kind if back else ""))
    if not tool:
        return r
    r = replace(r, tool=tool)
    if not REGISTRY[tool].kinds:
        return replace(r, subject=None, other=None)
    if back:
        return replace(r, subject="same", other=None)
    return replace(r, subject=typed[0], other=typed[1] if tool == "calls_between" else None) if typed else r


def route(q: Tagged, recent: list[Turn], model, long_before: str = "") -> Route:
    schema = route_schema(q, recent)
    history = long_before + "".join(f"Earlier: {_TAGS.sub('it', t.question_tagged)[:200]} -> {t.route.tool}\n" for t in recent[-RECENT_TURNS:])
    said_in_english = in_english(q.text) if detect_language(q.text) == "tanglish" else ""
    english = f"\nWord by word in English: {said_in_english}" if said_in_english else ""
    for _ in range(2):
        r = _parse(model.complete(SYSTEM, f"{history}Question: {q.text}{english}", schema, 80), q, recent)
        if r:
            text = q.text + english
            if said_in_english:
                r = _settle(r, q, recent, said_in_english)
            said = [p for p, words in _WHEN.items() if words.search(text)]
            if len(said) == 1:
                r = replace(r, period=said[0])
            elif not said and r.period in PERIODS and not _TIME_WORD.search(text):
                r = replace(r, period="all")                    # no time was mentioned, so none may be added
            if r.tool == "top_contacts" and _WITH.search(q.text) and len([t for t in q.values if t[0] == "P"]) == 2:
                first, second = [t for t in q.values if t[0] == "P"]
                return replace(r, tool="calls_between", subject=first, other=second)        # "P1 spoke with P2"
            if r.tool == "legal" and not LEGAL_WORDS.search(text):
                return CLARIFY
            if _MONEY.search(q.text) and (r.tool == "find_transactions" and _WHERE.search(q.text) or r.tool == "locations" and (r.subject or "")[:1] not in ("P", "H")):
                return replace(r, tool="money_trail")           # "panam enga pochu": where the money went, not a list and not where a phone was
            if r.tool == "number_profile" and (r.subject or "")[:1] == "I":
                return replace(r, tool="connections")           # a handset has no phone profile, only links
            return r
    return CLARIFY
