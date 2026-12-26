from datetime import date

import pytest

from app.ai.tools import REGISTRY, Fact, Item, MissingArgument, Source, Tool, ToolResult, WrongKind, period_range

NAMES = {
    "number_profile", "top_contacts", "call_activity", "calls_between", "call_patterns", "calls_near_payments",
    "money_trail", "find_transactions", "ip_sessions", "connections", "next_steps", "case_summary", "legal",
    "draft_document", "clarify", "unsupported", "locations",
}


def test_registry_is_exactly_the_agreed_tools():
    assert set(REGISTRY) == NAMES
    assert all(REGISTRY[n].name == n and REGISTRY[n].description for n in NAMES)


def test_fact_without_a_source_is_impossible():
    with pytest.raises(ValueError):
        Fact("F1", "calls_with", "14", [])


def test_source_needs_a_row_or_page():
    with pytest.raises(ValueError):
        Source(1, "cdr.csv", None, None)


def test_missing_argument_is_named():
    with pytest.raises(MissingArgument, match="subject"):
        REGISTRY["top_contacts"].call(1)
    with pytest.raises(MissingArgument, match="other"):
        REGISTRY["calls_between"].call(1, subject=Item("P", "5000000001"))


def test_wrong_kind_is_refused():
    with pytest.raises(WrongKind):
        REGISTRY["top_contacts"].call(1, subject=Item("A", "001234567890123"))


def test_tool_receives_its_arguments():
    got = {}
    t = Tool("x", "d", ("subject",), "P", lambda case_id, **a: got.update(a, case_id=case_id) or ToolResult("x", []), ("hours",))
    t.call(7, subject=Item("P", "5000000001"), hours=(2, 4))
    assert got["case_id"] == 7 and got["subject"].value == "5000000001" and got["hours"] == (2, 4)


@pytest.mark.parametrize("period,expected", [
    ("all", None),
    ("today", (date(2026, 3, 1), date(2026, 3, 1))),
    ("last_7_days", (date(2026, 2, 23), date(2026, 3, 1))),
    ("this_month", (date(2026, 3, 1), date(2026, 3, 1))),
    ("last_month", (date(2026, 2, 1), date(2026, 2, 28))),
])
def test_periods(period, expected):
    assert period_range(period, today=date(2026, 3, 1)) == expected


def test_last_month_in_january():
    assert period_range("last_month", today=date(2026, 1, 9)) == (date(2025, 12, 1), date(2025, 12, 31))


def test_dates_in_question():
    a, b = date(2026, 11, 12), date(2026, 11, 14)
    assert period_range("dates_in_question", dates=[b, a]) == (a, b)
    assert period_range("dates_in_question", dates=[a]) == (a, a)
    with pytest.raises(MissingArgument, match="date"):
        period_range("dates_in_question", dates=[])
