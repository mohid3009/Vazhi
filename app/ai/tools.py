"""The fixed list of things the assistant can do, and the shape of their results.

A Fact cannot exist without a source, so an uncited answer cannot be built.
The run functions below are FAKES with synthetic data. Task 9 replaces them.
"""
import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable


class MissingArgument(Exception):
    pass


class WrongKind(Exception):
    pass


@dataclass(frozen=True)
class Source:
    case_id: int
    file: str
    row: int | None = None
    page: int | None = None

    def __post_init__(self):
        if self.row is None and self.page is None:
            raise ValueError("a source needs a row or a page")


@dataclass(frozen=True)
class Item:
    """Something from the question. kind is the tag letter: P A I N M D H."""
    kind: str
    value: str


@dataclass(frozen=True)
class Fact:
    key: str            # F1, F2, ... the slot name used in model-written text
    label: str          # a key under "labels" in wording.json
    value: str
    sources: list[Source]
    about: str = ""     # who or what the value concerns, such as the other phone number

    def __post_init__(self):
        if not self.sources:
            raise ValueError(f"fact {self.key} has no source")


@dataclass(frozen=True)
class ToolResult:
    tool: str
    facts: list[Fact]                                   # empty = not in the records
    rows: list[dict] = field(default_factory=list)
    period: tuple[date, date] | None = None
    searched_for: str | None = None
    hours: tuple[int, int] | None = None                # set only if the tool really limited itself to them


@dataclass(frozen=True)
class Tool:
    name: str
    description: str                                    # one line, shown to the model
    needs: tuple[str, ...]                              # from: "subject", "other"
    kinds: str                                          # tag letters accepted for subject and other
    run: Callable[..., ToolResult]

    def call(self, case_id: int, *, subject: Item | None = None, other: Item | None = None,
             period: tuple[date, date] | None = None, limit: int = 10, hours: tuple[int, int] | None = None,
             lang: str = "en") -> ToolResult:
        given = {"subject": subject, "other": other}
        for name in self.needs:
            if given[name] is None:
                raise MissingArgument(name)
        for item in (subject, other):
            if item and item.kind not in self.kinds:
                raise WrongKind(f"{self.name} does not take {item.kind}")
        if subject and subject == other:
            raise MissingArgument("other")
        return self.run(case_id, subject=subject, other=other, period=period, limit=limit, hours=hours, lang=lang)


def period_range(period: str, today: date | None = None, dates: list[date] = ()) -> tuple[date, date] | None:
    today = today or date.today()
    if period == "all":
        return None
    if period == "today":
        return today, today
    if period == "last_7_days":
        return today - timedelta(days=6), today
    if period == "this_month":
        return today.replace(day=1), today
    if period == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end.replace(day=calendar.monthrange(end.year, end.month)[1])
    if period == "dates_in_question":
        if not dates:
            raise MissingArgument("date")
        return min(dates), max(dates)
    raise ValueError(period)


# ---------- FAKE data until Task 9 ----------
KNOWN = {"5000000001", "5000000002", "5000000003", "001234567890123", "350000000000017", "10.0.0.7", "Murugan S", "480000"}


def _fake(tool: str, *facts: tuple[str, str, str]):
    def run(case_id: int, *, subject=None, other=None, period=None, hours=None, **_) -> ToolResult:
        for item in (subject, other):
            if item and item.kind != "D" and item.value not in KNOWN:
                return ToolResult(tool, [], period=period, searched_for=item.value, hours=hours)
        made = [Fact(f"F{i}", label, value, [Source(case_id, "SYNTHETIC_records.csv", 10 + i)], about)
                for i, (label, value, about) in enumerate(facts, 1)]
        return ToolResult(tool, made, period=period, searched_for=subject.value if subject else None, hours=hours)
    return run


def _nothing(tool: str):
    return lambda case_id, **_: ToolResult(tool, [])


_CONTACTS = (("calls_with", "14", "5000000002"), ("calls_with", "6", "5000000003"))
_PAYMENT = ("payment", "₹4,80,000", "001234567890123")

REGISTRY: dict[str, Tool] = {t.name: t for t in [
    Tool("number_profile", "Everything known about one phone number: owner, calls, handsets, accounts.", ("subject",), "PH",
         _fake("number_profile", ("holder", "Murugan S", "5000000001"), ("call_total", "20", "5000000001"), ("handset", "350000000000017", "5000000001"))),
    Tool("top_contacts", "Who one phone number talks to most, and repeat or one-time contacts.", ("subject",), "PH", _fake("top_contacts", *_CONTACTS)),
    Tool("call_activity", "When a phone was used: busiest days, first and last calls, calls at certain hours.", ("subject",), "PH",
         _fake("call_activity", ("busiest_day", "9", "12 Nov 2026"), ("first_call", "06:12", "12 Nov 2026"), ("last_call", "23:48", "12 Nov 2026"))),
    Tool("calls_between", "Whether two given phone numbers called each other.", ("subject", "other"), "PH", _fake("calls_between", _CONTACTS[0])),
    Tool("call_patterns", "Unusual calling: call forwarding, night calls, sudden spikes.", (), "PH",
         _fake("call_patterns", ("night_calls", "5", "5000000001"), ("call_spike", "9", "12 Nov 2026"))),
    Tool("calls_near_payments", "Calls made shortly before or after money moved.", (), "PHAMD", _fake("calls_near_payments", ("call_near_payment", "13:58", "5000000002"), _PAYMENT)),
    Tool("money_trail", "Follow the money: where it went, and which accounts received it.", (), "AMH",
         _fake("money_trail", _PAYMENT, ("last_balance", "₹1,00,000", "001234567890123"))),
    Tool("find_transactions", "List bank transactions for an account, person, amount or date.", (), "AMHD", _fake("find_transactions", _PAYMENT)),
    Tool("ip_sessions", "Internet sessions and IP addresses.", (), "NPH", _fake("ip_sessions", ("ip_session", "3", "10.0.0.7"))),
    Tool("connections", "How things are linked: shared phones, handsets or accounts, and other cases.", (), "PAINH",
         _fake("connections", ("shared_handset", "5000000002", "5000000001"))),
    Tool("next_steps", "What the officer should do next.", (), "",
         _fake("next_steps", ("step_call_records", "14", "5000000002"), ("step_statement", "₹2,45,000", "001234567890123"))),
    Tool("case_summary", "Summary of all evidence in the case so far.", (), "",
         _fake("case_summary", ("call_total", "20", "5000000001"), _PAYMENT, _CONTACTS[0])),
    Tool("legal", "Law sections that may apply. Only when the officer asks about law.", (), "", _nothing("legal")),
    Tool("draft_document", "Write a letter, notice, report or email.", (), "", _fake("draft_document", ("call_total", "20", "5000000001"), _PAYMENT)),
    Tool("clarify", "The question is unclear, a greeting, or not a real question.", (), "", _nothing("clarify")),
    Tool("unsupported", "Not about this case's records, such as news, opinions or guilt.", (), "", _nothing("unsupported")),
]}
