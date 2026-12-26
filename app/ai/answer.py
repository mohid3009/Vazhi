"""Words the answers. render() uses fixed wording only. write() lets the model arrange
the same facts into sentences, and falls back to render() if check() finds a problem."""
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.ai.route import LEGAL_WORDS
from app.ai.server import ModelUnavailable
from app.ai.text import TAMIL
from app.ai.tools import Fact, Source, ToolResult

_HERE = Path(__file__).parent
WORDING = json.loads((_HERE / "wording.json").read_text(encoding="utf-8"))
LEGAL_LABEL = {
    "en": "Advisory. Subject to verification by the Legal Cell.",
    "ta": "ஆலோசனை மட்டுமே. Legal Cell சரிபார்க்க வேண்டும்.",
}
WRITTEN_LABEL = {
    "en": "Written by AI. Check before use.",
    "ta": "AI எழுதியது. பயன்படுத்தும் முன் சரிபார்க்கவும்.",
}
_MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split(),
}


@dataclass(frozen=True)
class Answer:
    text: str
    sources: list[Source]
    label: str | None = None
    written_by_model: bool = False


def reply_language(lang: str) -> str:
    """Tanglish questions get Tamil script with everyday English terms."""
    return "en" if lang == "en" else "ta"


def message(name: str, lang: str, **values: str) -> str:
    return WORDING["messages"][reply_language(lang)][name].format_map(values)


def phrase(f: Fact, lang: str) -> str:
    return WORDING["labels"][f.label][reply_language(lang)].format_map({"value": f.value, "about": f.about})


def _day(d: date, lang: str) -> str:
    return f"{d.day} {_MONTHS[lang][d.month - 1]} {d.year}"


def _period(result: ToolResult, lang: str) -> list[str]:
    if not result.period:
        return []
    return [message("period", lang, start=_day(result.period[0], lang), end=_day(result.period[1], lang))]


def all_sources(result: ToolResult) -> list[Source]:
    return list(dict.fromkeys(s for f in result.facts for s in f.sources))


def render(result: ToolResult, lang: str) -> Answer:
    lang = reply_language(lang)
    words = WORDING["tools"][result.tool][lang]
    label = LEGAL_LABEL[lang] if result.tool == "legal" else None
    if not result.facts:
        first = message("searched", lang, item=result.searched_for) if result.searched_for else words["not_found"]
        return Answer("\n".join([first, *_period(result, lang)]), [], label)
    lines = [words["found"], *(f"• {phrase(f, lang)}" for f in result.facts), *_period(result, lang)]
    return Answer("\n".join(lines), all_sources(result), label)


def checked_provisions(entries: list[dict] | None = None) -> list[dict]:
    """Only law a named legal expert has checked may reach an officer."""
    if entries is None:
        entries = json.loads((_HERE / "legal.json").read_text(encoding="utf-8"))
    return [e for e in entries if e.get("checked_by", "").strip()]


# ---------- Model-written text ----------
# The model sees what each slot is about, never its value. Every rule below errs towards
# rejecting, because the cost of a rejection is only plainer wording.
_SLOT = re.compile(r"\{(F\d+)\}")
_BANNED = re.compile(r"\b(guilty|criminals?|culprits?)\b|குற்றவாளி", re.I)
_NUMBER_WORDS = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|(twen|thir|for|fif|six|seven|eigh|nine)ty"
    r"|hundreds?|thousands?|lakhs?|crores?|dozens?|once|twice|thrice)\b"
    rf"|(?<![{TAMIL}])(ஒன்று|ஒரு|இரண்டு|இரு|மூன்று|நான்கு|ஐந்து|ஆறு|ஏழு|எட்டு|ஒன்பது|பத்து|பதின|பன்னிரண்டு|இருபது|முப்பது"
    r"|நாற்பது|ஐம்பது|அறுபது|எழுபது|எண்பது|தொண்ணூறு|நூறு|ஆயிரம்|லட்சம்|கோடி)", re.I)
_DENIAL = re.compile(r"\b(not?|never|none|without|false|untrue|den(y|ies|ied))\b|n['’]t\b|இல்லை|வில்லை|அல்ல", re.I)
_CAPITALISED_OK = set("""
a an the this that these those there it its they their in on at of for from to with and also please records record
evidence case summary next steps step suggested first then finally after before during call calls bank account accounts
payment payments statement statements request verify indicator indicators according based as which both together
report letter notice subject facts respected sir madam officer police phone number numbers sim imei ip atm upi cdr sms ai
""".split())


def _sentences(draft: str) -> list[str]:
    return [s for s in (p.strip(" \t•*-") for p in re.split(r"[.!?।\n]+", draft)) if s]


def check(draft: str, facts: list[Fact], lang: str = "en") -> list[str]:
    """Problems in model-written text. An empty list means it may be shown.
    Known limit: an invented name in Tamil or lower case is not caught, so the text is labelled."""
    lang = reply_language(lang)
    slots, bare = _SLOT.findall(draft), _SLOT.sub(" ", draft)
    keys = {f.key for f in facts}
    linking = {x for line in WORDING["linking"][lang] for x in _sentences(line)}
    has_tamil = bool(re.search(f"[{TAMIL}]", bare))
    found = {
        "digit outside a slot": any(c.isnumeric() for c in bare),
        "unknown slot": not keys.issuperset(slots) or "{" in bare or "}" in bare,
        "fact left out": not keys.issubset(slots),
        "sentence without a source": any(not _SLOT.search(s) and s not in linking for s in _sentences(draft)),
        "banned word": bool(_BANNED.search(bare)),
        "legal text not requested": bool(LEGAL_WORDS.search(bare)),
        "unexpected name": any(w.lower() not in _CAPITALISED_OK for w in re.findall(r"\b[A-Z]\w*", bare)),
        "number word": bool(_NUMBER_WORDS.search(bare)),
        "denies a fact": bool(_DENIAL.search(bare)),
        "wrong language": has_tamil if lang == "en" else not has_tamil,
    }
    return [problem for problem, present in found.items() if present]


_WRITE_SYSTEM = """You join facts into a few short, plain sentences for a police officer. Reply with JSON only.
Each fact is a slot such as {F1}. A slot is replaced later by a complete phrase, such as "14 calls with" and a number.
Rules:
- Use every slot exactly once, written exactly as given. Every sentence must contain a slot.
- Never write a number, name, date, amount, law or opinion. Never say who did wrong.
"""
_WRITE_LANGUAGE = {
    "en": 'Write in English. Example: {"text":"The records show {F1}. They also show {F2}."}',
    "ta": 'Write in simple Tamil script. Example: {"text":"பதிவுகளில் உள்ளவை: {F1}. மேலும் {F2}."}',
}
_TEXT_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
MAX_WRITTEN_FACTS = 12      # ponytail: longer lists read better as standard bullets


def write(result: ToolResult, lang: str, model) -> Answer:
    standard = render(result, lang)
    if not result.facts or len(result.facts) > MAX_WRITTEN_FACTS:
        return standard
    lang = reply_language(lang)
    slots = "\n".join(f"{{{f.key}}}: {WORDING['labels'][f.label]['describe']}" for f in result.facts)
    phrases = {f.key: phrase(f, lang) for f in result.facts}
    for _ in range(2):
        try:
            draft = json.loads(model.complete(_WRITE_SYSTEM + _WRITE_LANGUAGE[lang], f"Task: {result.tool}\n{slots}", _TEXT_SCHEMA, 400))["text"]
        except ModelUnavailable:
            return standard
        except (ValueError, KeyError, TypeError):
            continue
        if isinstance(draft, str) and not check(draft, result.facts, lang):
            text = _SLOT.sub(lambda m: phrases[m[1]], draft.strip())
            return Answer("\n".join([text, *_period(result, lang)]), standard.sources, WRITTEN_LABEL[lang], True)
    return standard
