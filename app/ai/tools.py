"""The fixed list of things the assistant can do, and the shape of their results.

A Fact cannot exist without a source, so an uncited answer cannot be built.
The queries are in app/analysis.py, which connects them when the app starts.
"""
import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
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


def rupees(amount) -> str:
    whole, _, part = f"{abs(amount):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if amount < 0 else "") + "₹" + ",".join([*groups, tail]) + ("" if part == "00" else "." + part)


@dataclass(frozen=True)
class Item:
    """Something from the question. kind is the tag letter: P A I N M D H."""
    kind: str
    value: str

    def __str__(self):
        sign = self.value[:1] if self.value[:1] in "≥≤" else ""
        return f"{sign} {rupees(Decimal(self.value.lstrip('≥≤')))}".strip() if self.kind == "M" else self.value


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
    round_from: Decimal | None = None                   # set if only round amounts from this one up are listed
    rapid: tuple[int, int] | None = None                # set if only money that left quickly is listed: percent, minutes


@dataclass(frozen=True)
class Tool:
    name: str
    description: str                                    # one line, shown to the model
    needs: tuple[str, ...]                              # from: "subject", "other"
    kinds: str                                          # tag letters accepted for subject and other
    run: Callable[..., ToolResult]
    takes: tuple[str, ...] = ()                         # limits it applies: "other", "period", "hours". The officer is asked about any other limit

    def call(self, case_id: int, *, subject: Item | None = None, other: Item | None = None,
             period: tuple[date, date] | None = None, limit: int = 10, hours: tuple[int, int] | None = None,
             lang: str = "en", **more) -> ToolResult:
        given = {"subject": subject, "other": other}
        for name in self.needs:
            if given[name] is None:
                raise MissingArgument(name)
        for item in (subject, other):
            if item and item.kind not in self.kinds:
                raise WrongKind(f"{self.name} does not take {item.kind}")
        if subject and subject == other:
            raise MissingArgument("other")
        if other and "other" not in self.takes:
            raise MissingArgument("not_used")
        if period and "period" not in self.takes or hours and "hours" not in self.takes:
            raise MissingArgument("cannot_limit")
        return self.run(case_id, subject=subject, other=other, period=period, limit=limit, hours=hours, lang=lang, **more)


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


def _not_connected(case_id: int, **_) -> ToolResult:
    raise RuntimeError("the tools are not connected to the records")


REGISTRY: dict[str, Tool] = {t.name: t for t in [
    Tool("number_profile", "Everything known about one phone number: whose name it is in, calls, handsets, accounts.", ("subject",), "PH", _not_connected),
    Tool("top_contacts", "Who one phone number talks to most, and repeat or one-time contacts.", ("subject",), "PH", _not_connected, ("period", "hours")),
    Tool("call_activity", "When a phone was used: busiest days, first and last calls, calls at certain hours.", ("subject",), "PH", _not_connected, ("period", "hours")),
    Tool("calls_between", "Whether two given phone numbers called each other.", ("subject", "other"), "PH", _not_connected, ("other", "period", "hours")),
    Tool("call_patterns", "Unusual calling: call forwarding, night calls, sudden spikes.", (), "PH", _not_connected, ("period", "hours")),
    Tool("calls_near_payments", "Calls made shortly before or after money moved.", (), "PHAMD", _not_connected, ("period",)),
    Tool("money_trail", "Follow the money onward: where it went after it was sent, and who ended up with it.", (), "AMH", _not_connected, ("other", "period")),
    Tool("find_transactions", "List payments into or out of an account, or by person, amount or date.", (), "AMHD", _not_connected, ("other", "period", "hours")),
    Tool("ip_sessions", "Internet sessions and IP addresses.", (), "NPH", _not_connected, ("period", "hours")),
    Tool("locations", "Which cell towers, cities or areas a phone was in. Never for money.", ("subject",), "PH", _not_connected, ("period", "hours")),
    Tool("connections", "How things are linked: SIMs used in a handset, shared phones or accounts, and other cases.", (), "PAINH", _not_connected, ("other",)),
    Tool("next_steps", "What the officer should do next.", (), "", _not_connected),
    Tool("case_summary", "Summary of all evidence in the case so far.", (), "", _not_connected),
    Tool("legal", "Law sections that may apply. Only when the officer asks about law.", (), "", _not_connected),
    Tool("draft_document", "Write a letter, notice, report or email.", (), "", _not_connected),
    Tool("clarify", "The question is unclear, a greeting, or not a real question.", (), "", _not_connected),
    Tool("unsupported", "Things these records never hold: what was said, messages, photos, vehicles, news, weather, opinions or guilt.", (), "", _not_connected),
]}
