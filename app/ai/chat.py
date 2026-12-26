"""The way in: ask() for typed questions, press() for menu buttons.

`store` keeps history and the audit trail, always by case and officer. It provides
known_names, turns, save_turn, save_message and audit.
"""
from dataclasses import replace
from datetime import date

from app.ai.answer import Answer, message, render, write
from app.ai.route import CLARIFY, Route, Turn, last_subject, route
from app.ai.server import ModelUnavailable
from app.ai.text import Tagged, detect_language, tag
from app.ai.tools import REGISTRY, Item, MissingArgument, WrongKind, period_range

WRITTEN_TOOLS = {"case_summary", "next_steps", "draft_document"}
MAX_QUESTION = 500          # characters; keeps the prompt inside the model's 4,096 tokens
_ASK_WHICH = {"subject": "which", "other": "which_other", "date": "which_date"}


def ask(case_id: int, user_id: int, question: str, store, model) -> Answer:
    lang = detect_language(question)
    store.save_message(case_id, user_id, "officer", question)
    if len(question) > MAX_QUESTION:
        return _finish(case_id, user_id, "too_long", Answer(message("too_long", lang), []), store, model)
    q = tag(question, store.known_names(case_id))
    recent = store.turns(case_id, user_id)
    try:
        r = route(q, recent, model) if question.strip() else CLARIFY
    except ModelUnavailable:
        return _finish(case_id, user_id, "model_unavailable", Answer(message("model_down", lang), []), store, model)
    return _run(case_id, user_id, r, q, recent, lang, store, model)


def press(case_id: int, user_id: int, tool: str, lang: str, store, model,
          subject: Item | None = None, other: Item | None = None) -> Answer:
    """A menu button. No model is needed to understand it, so it works when the model is down."""
    given = {f"{i.kind}{n}": i for n, i in enumerate((subject, other), 1) if i}
    q = Tagged(" ".join([tool, *given]), {t: i.value for t, i in given.items()})
    tags = {id(i): t for t, i in given.items()}
    r = Route(tool, tags.get(id(subject)), tags.get(id(other)), "all", 10)
    store.save_message(case_id, user_id, "officer", " ".join([tool, *q.values.values()]))
    return _run(case_id, user_id, r, q, store.turns(case_id, user_id), lang, store, model)


def _item(name: str, given: str | None, q: Tagged, recent: list[Turn]) -> Item | None:
    if given == "same":
        earlier = last_subject(recent)
        if not earlier:
            raise MissingArgument(name)
        return earlier
    return Item(given[0], q.values[given]) if given else None


def _run(case_id: int, user_id: int, r: Route, q: Tagged, recent: list[Turn], lang: str, store, model) -> Answer:
    tool, subject = REGISTRY[r.tool], None
    try:
        subject, other = _item("subject", r.subject, q, recent), _item("other", r.other, q, recent)
        if not subject:
            # The model overlooked an item the officer typed. Never answer as if it was not there.
            unused = [t for t in q.values if t != r.other and t[0] != "D" and t[0] in tool.kinds]
            if len(unused) > 1:
                raise MissingArgument("subject")
            subject = _item("subject", unused[0], q, recent) if unused else None
        dates = [date.fromisoformat(v) for t, v in q.values.items() if t[0] == "D"]
        if dates and r.period == "all":
            r = replace(r, period="dates_in_question")
        result = tool.call(case_id, subject=subject, other=other, period=period_range(r.period, dates=dates),
                           limit=r.limit, hours=q.hours, lang=lang)
    except MissingArgument as e:
        answer = Answer(message(_ASK_WHICH[str(e)], lang), [])
    except WrongKind:
        answer = Answer(message("wrong_kind", lang), [])
    else:
        answer = write(result, lang, model) if r.tool in WRITTEN_TOOLS else render(result, lang)
    store.save_turn(case_id, user_id, Turn(q.text, r, subject))
    return _finish(case_id, user_id, r.tool, answer, store, model)


def _finish(case_id: int, user_id: int, action: str, answer: Answer, store, model) -> Answer:
    store.save_message(case_id, user_id, "assistant", answer.text)
    try:
        info = model.info
    except ModelUnavailable:
        info = None
    store.audit(case_id, user_id, action, sorted({s.file for s in answer.sources}), info)
    return answer
