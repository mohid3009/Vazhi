"""What was asked earlier in one case, by one officer.

The model reads only the last few questions. Older ones are folded into a short summary, which is stored
with the case (main.Store.memory). It holds what was asked about, never an answer, so it cannot go stale.
"""
import re

from app.ai.answer import WORDING, message, reply_language
from app.ai.text import Tagged

SHOWN = 15
_NOT_TOPICS = {"clarify", "unsupported"}
_RECALL = re.compile(
    r"\bwhat (?:all )?(?:did|have) (?:i|we) (?:already )?(?:ask|discuss|check|look(?:ed)? at|cover|talk(?:ed)? about)"
    r"|\b(?:my|our) (?:earlier|previous|past|old) (?:questions?|chats?|conversations?|discussions?)\b"
    r"|\b(?:summari[sz]e|recap|summary of)\b.{0,20}\b(?:chat|conversation|discussion)s?\b"
    r"|\b(?:naan|naa|naama|namma|naanga)\b.{0,30}\b(?:kett?en|kett?om|pesinom|paathom|paarthom)\b"
    r"|(?:நான்|நாம்|நாங்கள்).{0,40}(?:கேட்டேன்|கேட்டோம்|பேசினோம்|பார்த்தோம்|கேட்டவை)|(?:முந்தைய|பழைய) (?:கேள்விகள|உரையாடல)|உரையாடல\S* சுருக்க", re.I)


def asked(question: str, q: Tagged) -> bool:
    return not q.values and bool(_RECALL.search(question))


def fold(memory: dict | None, turns: list) -> dict:
    """Adds turns to a summary: {"questions": n, "items": [[kind, value, {tool: times}], ...]}, oldest item first."""
    m = memory or {"questions": 0, "items": []}
    items = {(k, v): dict(tools) for k, v, tools in m["items"]}
    for t in turns:
        if t.route.tool in _NOT_TOPICS:
            continue
        key = (t.subject.kind, t.subject.value) if t.subject else ("", "")
        tools = items.pop(key, {})              # taken out and put back, so the latest is last
        items[key] = {**tools, t.route.tool: tools.get(t.route.tool, 0) + 1}
    return {"questions": m["questions"] + len(turns), "items": [[k, v, tools] for (k, v), tools in items.items()]}


def for_model(memory: dict | None) -> str:
    """One line without any value. The model sees tags, never real numbers or names."""
    if not memory or not memory["items"]:
        return ""
    kinds: dict[str, dict[str, int]] = {}
    for kind, _value, tools in memory["items"]:
        for tool, n in tools.items():
            of = kinds.setdefault(kind or "the whole case", {})
            of[tool] = of.get(tool, 0) + n
    return "Long before: " + "; ".join(f"{k}: {', '.join(sorted(v, key=v.get, reverse=True)[:3])}" for k, v in kinds.items()) + "\n"


def tell(memory: dict, lang: str) -> str:
    """The summary, for the officer."""
    lang = reply_language(lang)
    if not memory["items"]:
        return message("nothing_asked", lang)
    lines = [message("asked_so_far", lang, n=str(memory["questions"]))]
    for _kind, value, tools in list(reversed(memory["items"]))[:SHOWN]:
        what = ", ".join(WORDING["topics"][tool][lang] + (f" ({n})" if n > 1 else "") for tool, n in tools.items())
        lines.append(f"• {value or message('whole_case_topic', lang)}: {what}")
    if len(memory["items"]) > SHOWN:
        lines.append(message("more_topics", lang, n=str(len(memory["items"]) - SHOWN)))
    return "\n".join(lines)
