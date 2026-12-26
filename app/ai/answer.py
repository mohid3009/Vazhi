"""Words the answers. render() uses fixed wording only, with no model."""
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.ai.tools import Fact, Source, ToolResult

_HERE = Path(__file__).parent
WORDING = json.loads((_HERE / "wording.json").read_text(encoding="utf-8"))
LEGAL_LABEL = {
    "en": "Advisory. Subject to verification by the Legal Cell.",
    "ta": "ஆலோசனை மட்டுமே. Legal Cell சரிபார்க்க வேண்டும்.",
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
