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
from app.ai.tools import Fact, Source, ToolResult, rupees

_HERE = Path(__file__).parent
WORDING = json.loads((_HERE / "wording.json").read_text(encoding="utf-8"))
LEGAL_LABEL = {
    "en": "Advisory. Not yet checked. Subject to verification by the Legal Cell.",
    "ta": "ஆலோசனை மட்டுமே. இன்னும் சரிபார்க்கவில்லை. சட்டப் பிரிவு அலுவலகம் சரிபார்க்க வேண்டும்.",
}
WRITTEN_LABEL = {
    "en": "Written by AI. Check before use.",
    "ta": "ஏஐ எழுதியது. பயன்படுத்தும் முன் சரிபார்க்கவும்.",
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
    other: dict | None = None       # the same in the other language, for when the officer switches the view


def reply_language(lang: str) -> str:
    """Tanglish questions get Tamil script."""
    return "en" if lang == "en" else "ta"


def message(name: str, lang: str, **values: str) -> str:
    return WORDING["messages"][reply_language(lang)][name].format_map(values)


_MODES = {"ATM": "ஏடிஎம்", "CASH": "ரொக்கம்", "CHEQUE": "காசோலை", "POS": "கடைக் கட்டணம்", "CHARGES": "வங்கிக் கட்டணம்", "INTEREST": "வட்டி"}


def _tamil(text: str) -> str:
    """The words code itself puts into a value: months and "port". Names and addresses from records stay as they are."""
    text = re.sub(rf"(?<=\b\d )({'|'.join(_MONTHS['en'])})(?= \d{{4}}\b)|(?<=\b\d\d )({'|'.join(_MONTHS['en'])})(?= \d{{4}}\b)", lambda m: _MONTHS["ta"][_MONTHS["en"].index(m[0])], text)
    return re.sub(r", port (?=\d+\))", ", இணைப்பு எண் ", text)


def phrase(f: Fact, lang: str) -> str:
    value, about = f.value, f.about
    if reply_language(lang) == "ta":
        value, about = _tamil(value), _MODES.get(about, about) if f.label == "payment_ends" else _tamil(about)
    return WORDING["labels"][f.label][reply_language(lang)].format_map({"value": value, "about": about})


def _day(d: date, lang: str) -> str:
    return f"{d.day} {_MONTHS[lang][d.month - 1]} {d.year}"


def _scope(result: ToolResult, lang: str) -> list[str]:
    """What the answer covers, so a misread question is visible to the officer."""
    lines = []
    if result.facts and result.searched_for:
        lines.append(message("about", lang, item=result.searched_for))
    if result.period:
        lines.append(message("period", lang, start=_day(result.period[0], lang), end=_day(result.period[1], lang)))
    if result.round_from:
        lines.append(message("round_only", lang, amount=rupees(result.round_from)))
    if result.rapid:
        lines.append(message("rapid_only", lang, percent=str(result.rapid[0]), minutes=str(result.rapid[1])))
    if result.hours:
        lines.append(message("hours", lang, start=str(result.hours[0]), end=str(result.hours[1])))
    return lines


def all_sources(result: ToolResult) -> list[Source]:
    return list(dict.fromkeys(s for f in result.facts for s in f.sources))


def render(result: ToolResult, lang: str) -> Answer:
    lang = reply_language(lang)
    words = WORDING["tools"][result.tool][lang]
    label = LEGAL_LABEL[lang] if result.tool == "legal" else None
    if not result.facts:
        first = message("searched", lang, item=result.searched_for) if result.searched_for else words["not_found"]
        return Answer("\n".join([first, *_scope(result, lang)]), [], label)
    found = words["found"] if any(f.label != "no_time" for f in result.facts) else words["not_found"]
    if result.tool == "case_summary":       # under headings, in the order the headings are listed
        put = [(s[lang], [f for f in result.facts if f.label in s["labels"].split()]) for s in WORDING["sections"]]
        rest = [f for f in result.facts if not any(f in facts for _, facts in put)]         # nothing is dropped for want of a heading
        lines = [found, *(f"• {phrase(f, lang)}" for f in rest), *(x for head, facts in put if facts for x in (head, *(f"• {phrase(f, lang)}" for f in facts)))]
    else:
        lines = [found, *(f"• {phrase(f, lang)}" for f in result.facts)]
    lines += _scope(result, lang)
    return Answer("\n".join(lines), all_sources(result), label)


def provisions(incident: date) -> list[dict]:
    """The law that was in force on the day of the incident: IPC before 1 July 2024, BNS from then on."""
    entries = json.loads((_HERE / "legal.json").read_text(encoding="utf-8"))
    return [e for e in entries if e.get("from", "") <= incident.isoformat() < e.get("before", "9999")]


# ---------- Model-written text ----------
# The model sees what each slot is about, never its value. Every rule below errs towards
# rejecting, because the cost of a rejection is only plainer wording.
_SLOT = re.compile(r"\{(F\d+)\}")
_BANNED = re.compile(r"\b(guilty|criminals?|culprits?)\b|குற்றவாளி", re.I)
_LINKING_WORDS = {w for words in WORDING["linking_words"].values() for w in words.split()}


def _sentences(draft: str) -> list[str]:
    return [s for s in (p.strip(" \t•*-") for p in re.split(r"[.!?।\n]+", draft)) if s]


def check(draft: str, facts: list[Fact], lang: str = "en") -> list[str]:
    """Problems in model-written text. An empty list means it may be shown.
    Joining words must be on a fixed list, so opinions, names and denials cannot get in."""
    lang = reply_language(lang)
    slots, bare = _SLOT.findall(draft), _SLOT.sub(" ", draft)
    keys = {f.key for f in facts}
    linking = {x for line in WORDING["linking"][lang] for x in _sentences(line)}
    joins = _SLOT.sub(" ", ". ".join(s for s in _sentences(draft) if s not in linking))
    unlisted = [w for w in re.findall(r"[^\W\d_][\w\u0bbe-\u0bcd\u0bd7'’-]*", joins) if w.lower() not in _LINKING_WORDS]
    has_tamil = bool(re.search(f"[{TAMIL}]", bare))
    found = {
        "digit outside a slot": any(c.isnumeric() for c in bare),
        "unknown slot": not keys.issuperset(slots) or "{" in bare or "}" in bare,
        "fact left out": not keys.issubset(slots),
        "sentence without a source": any(not _SLOT.search(s) and s not in linking for s in _sentences(draft)),
        "banned word": bool(_BANNED.search(bare)),
        "legal text not requested": bool(LEGAL_WORDS.search(bare)),
        "unexpected name": any(w[0].isupper() for w in unlisted),
        "unlisted word": bool(unlisted),
        "repeated slot": len(slots) != len(set(slots)),
        "wrong language": has_tamil if lang == "en" else not has_tamil,
    }
    return [problem for problem, present in found.items() if present]


_WRITE_SYSTEM = """You join facts into a few short, plain sentences for a police officer. Reply with JSON only.
Each fact is a slot such as {F1}. A slot is replaced later by a complete phrase, such as "14 calls with" and a number.
Rules:
- Use every slot exactly once, written exactly as given. Every sentence must contain a slot.
- Join the slots using only words from the list below.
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
    try:            # once only: the model would give the same text again
        draft = json.loads(model.complete(_WRITE_SYSTEM + _WRITE_LANGUAGE[lang] + "\nAllowed words: " + WORDING["linking_words"][lang], f"Task: {result.tool}\n{slots}", _TEXT_SCHEMA, 400))["text"]
    except (ModelUnavailable, ValueError, KeyError, TypeError):
        return standard
    if isinstance(draft, str) and not check(draft, result.facts, lang):
        text = _SLOT.sub(lambda m: phrases[m[1]], draft.strip())
        return Answer("\n".join([text, *_scope(result, lang)]), standard.sources, WRITTEN_LABEL[lang], True)
    return standard
