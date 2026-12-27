"""The way in: ask() for typed questions, press() for menu buttons.

`store` keeps history and the audit trail, always by case and officer. It provides
known_names, turns, memory, save_turn, save_message and audit.
"""
import re
from dataclasses import replace
from datetime import date

from app.ai import memory
from app.ai.answer import Answer, message, render, reply_language, write
from app.ai.route import CLARIFY, RECENT_TURNS, Route, Turn, last_subject, route
from app.ai.server import ModelUnavailable
from app.ai.text import Tagged, detect_language, tag, wants
from app.ai.tools import REGISTRY, Item, MissingArgument, WrongKind, period_range

WRITTEN_TOOLS = {"case_summary", "next_steps", "draft_document"}
MAX_QUESTION = 500          # characters; keeps the prompt inside the model's 4,096 tokens
_ASK_WHICH = {"subject": "which", "other": "which_other", "date": "which_date"}
_NO_ITEMS = {"legal", "clarify", "unsupported"}         # these answer without looking anything up

# Words that point back to an earlier question. Models often miss them, and would answer for the whole case.
_REFERS = re.compile(
    r"\b(it|its|same|he|him|his|she|her|they|them|their|(that|this) (number|phone|account|person|sim|handset|money))\b"
    r"|\b(a[dt]he|adhu|athu|avan|avar|avaru|avanga|a(n|nd|nt)ha (number|account|panam|phone|aal|sim))\b"
    r"|அதே|அது|அவர்|அவன்|அந்தக?ப?்? ?(எண்|கணக்க|பண|நபர்|போன்)", re.I)


# "And the same number last month?" says who and when, but not what. Such a question asks the last thing again.
_FOLLOW_UP = set("""and what how about then also now again ok okay so same for in on of at from to between till the this that it its his her him number phone account person one
last previous month week today yesterday day days am pm
adhe athe adhu athu antha andha anda indha intha number ku oda pona kadandha kadantha maasam masam maadham vaaram innaiku innikku inniku netru nethu appo apo um kum la mudhal varai
அதே அது அந்த அந்தக் இந்த எண் எண்ணுக்கு எண்ணின் எண்ணும் கணக்கு கணக்கின் கணக்குக்கு கடந்த போன சென்ற மாதம் மாதத்தில் மாசம் வாரம் இன்று இன்னைக்கு நேற்று என்ன அப்போ சரி முதல் வரை""".split())
_NOT_REPEATED = {"clarify", "unsupported", "legal", "draft_document"}


def _again(r: Route, q: Tagged, recent: list[Turn]) -> tuple[Route, Tagged]:
    """The last search for a new item or time. The model often picks another search for these."""
    last = next((t for t in reversed(recent) if t.route.tool not in _NOT_REPEATED), None)
    words = re.findall(r"[^\W\d_][\w\u0b80-\u0bff]*", re.sub(r"\b[PAINMDH]\d+\b", " ", q.text).lower())
    if not last or not words or not _FOLLOW_UP.issuperset(words):
        return r, q
    tool, typed = REGISTRY[last.route.tool], [t for t in q.values if t[0] != "D"]
    timed = r.period != "all" or any(t[0] == "D" for t in q.values)
    if not (typed or timed or q.hours) or not tool.kinds or "other" in tool.needs or any(t[0] not in tool.kinds for t in typed) or timed and "period" not in tool.takes or q.hours and "hours" not in tool.takes:
        return r, q
    return replace(r, tool=tool.name, subject=None if typed or not last.subject else "same", other=None, limit=last.route.limit), replace(q, **wants(last.question_tagged))


_SHARED = re.compile(r"\b(?:the |a |one )?same (?:handset|device|imei|mobile handset)s?\b", re.I)
_SAME_ITEM = re.compile(r"\b(?:that|this|same) (?:account|person|number)\b|\b(?:a[dt]he|antha|andha) (?:account|aal)\b|(?:அதே|அந்தக?்?) ?(?:கணக்க|account|நபர்)", re.I)


def _both(lang: str, answer: Answer, standard) -> Answer:
    """Adds the standard wording in the other language, so saved chat follows the view."""
    second = "en" if reply_language(lang) == "ta" else "ta"
    return replace(answer, other={"lang": second, "text": standard(second)})


def _say(name: str, lang: str) -> Answer:
    return _both(lang, Answer(message(name, lang), []), lambda l: message(name, l))


def ask(case_id: int, user_id: int, question: str, store, model, view: str | None = None, documents=None) -> Answer:
    """`documents` prepares a letter or report the officer asked for. It has asked(question) and prepare(question, q, lang, earlier, dates)."""
    lang = detect_language(question)
    if lang == "tanglish" and view:         # a mix of both languages is answered in the one on screen
        lang = view
    store.save_message(case_id, user_id, "officer", question)
    if len(question) > MAX_QUESTION:
        return _finish(case_id, user_id, "too_long", _say("too_long", lang), store, model)
    q = tag(question, store.known_names(case_id))
    recent = store.turns(case_id, user_id)
    if memory.asked(question, q):
        so_far = memory.fold(store.memory(case_id, user_id), recent[-RECENT_TURNS:])
        said = lambda l: memory.tell(so_far, l)
        return _finish(case_id, user_id, "chat_history", _both(lang, Answer(said(lang), []), said), store, model)
    wanted = bool(documents and documents.asked(question))
    try:
        r = route(q, recent, model, memory.for_model(store.memory(case_id, user_id))) if question.strip() else CLARIFY
    except ModelUnavailable:
        r = CLARIFY
        if not wanted:
            return _finish(case_id, user_id, "model_unavailable", _say("model_down", lang), store, model)
    r, q = _again(r, q, recent)
    if wanted:                  # the words are plain enough, whatever the model picked
        r = replace(r, tool="draft_document")
    if documents and r.tool == "draft_document":
        return _document(case_id, user_id, question, r, q, recent, lang, store, model, documents)
    if q.round or q.rapid:      # the model has no word for these, and would list every payment
        r = replace(r, tool="find_transactions")
    return _run(case_id, user_id, r, q, recent, lang, store, model)


def _document(case_id: int, user_id: int, question: str, r: Route, q: Tagged, recent: list[Turn], lang: str, store, model, documents) -> Answer:
    subject = None
    try:
        if q.unread:
            raise MissingArgument(q.unread)
        dates = sorted(date.fromisoformat(v) for t, v in q.values.items() if t[0] == "D")
        if len(dates) == 1 or len(dates) > 2:
            raise MissingArgument("which_dates")
        name = documents.prepare(question, q, reply_language(lang), last_subject(recent), dates or period_range(r.period, dates=[]))
        answer = _say(name, lang)
        subject = next((Item(t[0], v) for t, v in q.values.items() if t[0] in "PAH"), None)
    except MissingArgument as e:
        answer = _say(_ASK_WHICH.get(str(e), str(e)), lang)
    store.save_turn(case_id, user_id, Turn(q.text, replace(r, subject=None, other=None), subject))
    return _finish(case_id, user_id, r.tool, answer, store, model)


def press(case_id: int, user_id: int, tool: str, lang: str, store, model,
          subject: Item | None = None, other: Item | None = None) -> Answer:
    """A menu button. No model is needed to understand it, so it works when the model is down."""
    given = {f"{i.kind}{n}": i for n, i in enumerate((subject, other), 1) if i}
    q = Tagged(" ".join([tool, *given]), {t: i.value for t, i in given.items()})
    tags = {id(i): t for t, i in given.items()}
    r = Route(tool, tags.get(id(subject)), tags.get(id(other)), "all", 10)
    store.save_message(case_id, user_id, "officer", " ".join([tool, *q.values.values()]))
    return _run(case_id, user_id, r, q, store.turns(case_id, user_id), lang, store, model, button=True)


# "that account" means the last account asked about, even when a phone came after it.
_THAT = r"(?:that|this|the same|same|a[dt]he|a(?:nd|nt)ha|அதே|அந்தக?ப?்?) "
_NAMED = {"A": re.compile(_THAT + r"(?:bank )?(?:account|acct|கணக்க)", re.I), "I": re.compile(_THAT + r"(?:handset|imei|கைபேசி)", re.I),
          "P": re.compile(_THAT + r"(?:phone|sim|number|எண்|போன்)", re.I)}


def _earlier(tool, q: Tagged, recent: list[Turn]) -> Item | None:
    last = last_subject(recent)
    for kind, words in _NAMED.items():
        if kind in tool.kinds and words.search(q.text) and not (kind == "P" and last and last.kind in tool.kinds):       # "that number" can be an account number
            return next((t.subject for t in reversed(recent) if t.subject and t.subject.kind == kind), last)
    return last


def _item(name: str, given: str | None, q: Tagged, recent: list[Turn], tool) -> Item | None:
    if given == "same":
        earlier = _earlier(tool, q, recent)
        if not earlier:
            raise MissingArgument(name)
        return earlier
    return Item(given[0], q.values[given]) if given else None


def _items(r: Route, q: Tagged, recent: list[Turn]) -> tuple[Item | None, Item | None]:
    """The two items to look up. Everything the officer typed must be used, or they are asked."""
    tool = REGISTRY[r.tool]
    # A date is a period, not an item. "same" means nothing to a tool that covers the whole case.
    subject, other = (None if g and (g[0] == "D" or g == "same" and not tool.kinds) else g for g in (r.subject, r.other))
    # "Who used the same handset?" compares phones with each other. It does not point back to an earlier question.
    text = _SHARED.sub(" ", q.text)
    if text != q.text and not tool.needs and not _REFERS.search(text):
        subject, other = (None if g == "same" else g for g in (subject, other))
    if wants(q.text)["rapid"] and not _SAME_ITEM.search(q.text):       # "received money and sent it out": the money, not an earlier item
        text, subject = "", None if subject == "same" else subject
    if "other" not in tool.needs and other in ("same", subject):
        if "other" not in tool.takes or subject in (None, other):
            subject, other = subject or other, None
    # Overlooked by the model, or swapped for an earlier one.
    for t in [t for t in q.values if t[0] != "D" and t not in (subject, other)]:
        if subject in (None, "same"):
            subject = t
        elif "other" in tool.takes and other in (None, "same"):
            other = t
        else:
            raise MissingArgument("not_used")
    if not subject and tool.kinds and _REFERS.search(text if not tool.needs else q.text):
        subject = "same"
    if subject and subject[0] == "M" and not other and "other" in tool.takes and _SAME_ITEM.search(q.text):
        other = "same"
    if subject and not tool.kinds:
        raise MissingArgument("whole_case")
    first, second = _item("subject", subject, q, recent, tool), _item("other", other, q, recent, tool)
    if first and second and "M" in tool.kinds and "M" not in (first.kind, second.kind):
        raise MissingArgument("not_used")           # "accounts X and Y" could mean either one, or only payments between them
    return first, second


def _run(case_id: int, user_id: int, r: Route, q: Tagged, recent: list[Turn], lang: str, store, model, button: bool = False) -> Answer:
    tool, subject = REGISTRY[r.tool], None
    try:
        if r.tool in _NO_ITEMS:
            result = tool.call(case_id, lang=lang)
        else:
            if q.unread:
                raise MissingArgument(q.unread)
            subject, other = _items(r, q, recent)
            dates = [date.fromisoformat(v) for t, v in q.values.items() if t[0] == "D"]
            if dates:
                r = replace(r, period="dates_in_question")
            result = tool.call(case_id, subject=subject, other=other, period=period_range(r.period, dates=dates),
                               limit=r.limit, hours=q.hours, lang=lang, **({"round_only": True} if q.round else {}), **({"rapid_only": True} if q.rapid else {}))
            if result.facts:        # always say whose data this is
                result = replace(result, searched_for=", ".join(str(i) for i in (subject, other) if i) or None)
    except MissingArgument as e:
        answer = _say(_ASK_WHICH.get(str(e), str(e)), lang)
    except WrongKind:
        answer = _say("wrong_kind", lang)
    else:
        # A button must be instant, so it never waits for a stopped model to load.
        written = r.tool in WRITTEN_TOOLS and (not button or model.ready())
        answer = write(result, lang, model) if written else render(result, lang)
        if r.tool == "legal":               # each language has its own law text, and both carry the advisory label
            second = render(tool.call(case_id, lang="en" if reply_language(lang) == "ta" else "ta"), "en" if reply_language(lang) == "ta" else "ta")
            answer = _both(lang, answer, lambda l: second.text)
            answer.other["label"] = second.label
        else:
            answer = _both(lang, answer, lambda l: render(result, l).text)
    store.save_turn(case_id, user_id, Turn(q.text, r, subject))
    return _finish(case_id, user_id, r.tool, answer, store, model)


def _finish(case_id: int, user_id: int, action: str, answer: Answer, store, model) -> Answer:
    store.save_message(case_id, user_id, "assistant", answer.text, action, answer)
    try:
        info = model.info
    except ModelUnavailable:
        info = None
    store.audit(case_id, user_id, action, sorted({s.file for s in answer.sources}), info)
    return answer
