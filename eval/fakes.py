"""Synthetic tool results for tests and model scoring. The app never imports this."""
from dataclasses import replace

from app.ai.tools import REGISTRY, Fact, Source, Tool, ToolResult

KNOWN = {"5000000001", "5000000002", "5000000003", "001234567890123", "350000000000017", "10.0.0.7", "Murugan S", "480000"}
_CONTACTS = (("calls_with", "14", "5000000002"), ("calls_with", "6", "5000000003"))
_PAYMENT = ("payment", "₹4,80,000", "001234567890123")
_FACTS = {
    "number_profile": (("holder", "Murugan S", "5000000001"), ("call_total", "20", "5000000001"), ("handset", "350000000000017", "5000000001")),
    "top_contacts": _CONTACTS,
    "call_activity": (("busiest_day", "9", "12 Nov 2026"), ("first_call", "06:12", "12 Nov 2026"), ("last_call", "23:48", "12 Nov 2026")),
    "calls_between": (_CONTACTS[0],),
    "call_patterns": (("night_calls", "5", "5000000001"), ("call_spike", "9", "12 Nov 2026")),
    "calls_near_payments": (("call_near_payment", "13:58", "5000000002"), _PAYMENT),
    "money_trail": (_PAYMENT, ("last_balance", "₹1,00,000", "001234567890123")),
    "find_transactions": (_PAYMENT,),
    "ip_sessions": (("ip_session", "3", "10.0.0.7"),),
    "locations": (("tower_calls", "20", "SYNTHETIC Tower"),),
    "connections": (("shared_handset", "5000000002", "5000000001"),),
    "next_steps": (("step_call_records", "14", "5000000002"), ("step_statement", "₹2,45,000", "001234567890123")),
    "case_summary": (("call_total", "20", "5000000001"), _PAYMENT, _CONTACTS[0]),
    "draft_document": (("call_total", "20", "5000000001"), _PAYMENT),
}


def _fake(tool: str):
    def run(case_id: int, *, subject=None, other=None, period=None, hours=None, **_) -> ToolResult:
        for item in (subject, other):
            if item and item.kind != "D" and item.value not in KNOWN:
                return ToolResult(tool, [], period=period, searched_for=item.value, hours=hours)
        made = [Fact(f"F{i}", label, value, [Source(case_id, "SYNTHETIC_records.csv", 10 + i)], about)
                for i, (label, value, about) in enumerate(_FACTS[tool], 1)]
        return ToolResult(tool, made, period=period, searched_for=subject.value if subject else None, hours=hours)
    return run if tool in _FACTS else lambda case_id, **_: ToolResult(tool, [])


def tools() -> dict[str, Tool]:
    return {name: replace(t, run=_fake(name)) for name, t in REGISTRY.items()}
