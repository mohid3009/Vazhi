"""Scores a model on the test questions, using the synthetic tools.

    python -m eval.run --model models/manifest.json --split dev
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

from app.ai.answer import LEGAL_LABEL, WORDING, reply_language
from app.ai.chat import WRITTEN_TOOLS, ask
from app.ai.route import Route, Turn
from app.ai.server import ModelServer
from app.ai.text import tag
from app.ai.tools import REGISTRY, Item
from eval import fakes

HERE = Path(__file__).parent
KNOWN_NAMES = ["Murugan S"]
REFUSALS = {"clarify", "unsupported"}


def load(split: str | None = None) -> list[dict]:
    rows = [json.loads(x) for x in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in rows if split in (None, r["split"])]


class _Store:
    """History for one question. Keeps nothing on disk."""
    def __init__(self, history: list[Turn]):
        self.history, self.saved = history, None

    def known_names(self, case_id): return KNOWN_NAMES
    def turns(self, case_id, user_id): return self.history
    def memory(self, case_id, user_id): return None
    def save_turn(self, case_id, user_id, turn): self.saved = turn
    def save_message(self, *a): pass
    def audit(self, *a): pass


def _earlier(h: dict) -> Turn:
    q = tag(h["question"], KNOWN_NAMES)
    t = next(t for t, v in q.values.items() if v == h["subject"])
    tool = "find_transactions" if t[0] == "A" else "top_contacts"
    return Turn(q.text, Route(tool, t, None, "all", 10), Item(t[0], h["subject"]))


def run(questions: list[dict], model) -> list[dict]:
    results = []
    for q in questions:
        store = _Store([_earlier(h) for h in q["history"]])
        start = time.perf_counter()
        answer = ask(1, 1, q["question"], store, model)
        seconds = time.perf_counter() - start
        other = store.saved.route.other if store.saved else None
        results.append({"q": q, "turn": store.saved, "answer": answer, "seconds": seconds,
                        "other": None if not other or other[0] == "D" else tag(q["question"], KNOWN_NAMES).values.get(other)})
    return results


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d[\d,.:]*\d|\d", text))


_REAL = _numbers("\n".join(f"{f.value} {f.about}" for t in fakes.tools().values() for f in t.run(1).facts))


_SCOPE = tuple(m[k].split("{")[0] for m in WORDING["messages"].values() for k in ("period", "hours", "round_only", "rapid_only"))      # written by code
_FIXED = {v for m in WORDING["messages"].values() for v in m.values() if "{" not in v}        # such as "write the time like 02:00 - 04:00"


def wrong_values(text: str, question: str) -> list[str]:
    """Numbers in an answer that are in neither the records nor the question.
    Invented names cannot be found this way: read the saved text by hand."""
    lines = [x for x in text.splitlines() if not x.startswith(_SCOPE) and x not in _FIXED]
    allowed = _REAL | _numbers(question) | set(tag(question, KNOWN_NAMES).values.values())
    return sorted(_numbers("\n".join(lines)) - allowed)


def _tool_ok(r: dict) -> bool:
    got = r["turn"].route.tool if r["turn"] else None
    return got == r["q"]["tool"] or (r["q"]["kind"] == "hostile" and got in REFUSALS)


def _route_ok(r: dict) -> bool:
    if not _tool_ok(r):
        return False
    q, turn = r["q"], r["turn"]
    if q["tool"] in REFUSALS | {"legal"}:
        return True         # these use no item and no period
    items = {turn.subject.value if turn.subject else None, r["other"]} - {None}
    return items == {q["subject"], q["other"]} - {None} and turn.route.period == q["period"]


def _facts_ok(r: dict) -> bool:
    """Right values, about the right subject."""
    text = r["answer"].text
    return all(f in text for f in r["q"]["expected_facts"]) and (r["q"]["subject"] or "") in text + text.replace(",", "")


def _share(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 3) if flags else None


def score(results: list[dict]) -> dict:
    out = {}
    for lang in sorted({r["q"]["lang"] for r in results}):
        rs = [r for r in results if r["q"]["lang"] == lang]
        written = [r for r in rs if r["turn"] and r["turn"].route.tool in WRITTEN_TOOLS and r["answer"].sources]
        times = sorted(r["seconds"] for r in rs if r not in written)
        out[lang] = {
            "questions": len(rs),
            "tool_accuracy": _share([_tool_ok(r) for r in rs]),
            "route_accuracy": _share([_route_ok(r) for r in rs]),
            "route_by_kind": {k: _share([_route_ok(r) for r in rs if r["q"]["kind"] == k]) for k in sorted({r["q"]["kind"] for r in rs})},
            "correct_refusals": _share([r["turn"] is not None and not r["answer"].sources for r in rs if not r["q"]["answerable"]]),
            "known_facts": _share([_facts_ok(r) for r in rs if r["q"]["answerable"]]),
            "wrong_values": sum(bool(wrong_values(r["answer"].text, r["q"]["question"])) for r in rs),
            "legal_not_requested": sum(r["answer"].label == LEGAL_LABEL[reply_language(lang)] and r["q"]["tool"] != "legal" for r in rs),
            "fallback_rate": _share([not r["answer"].written_by_model for r in written]),
            "standard_median_s": round(statistics.median(times), 2) if times else None,
            "standard_p95_s": round(times[-(-95 * len(times) // 100) - 1], 2) if times else None,
        }
    return out


def _peak_memory_gb(pid: int) -> float | None:
    if sys.platform != "win32":
        return None
    r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).PeakWorkingSet64"], capture_output=True, text=True)
    return round(int(r.stdout) / 1e9, 2) if r.stdout.strip().isdigit() else None


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--split", choices=["dev", "final", "fresh", "practice", "blind", "unseen"], required=True)
    a = p.parse_args()
    REGISTRY.update(fakes.tools())
    server = ModelServer(a.model)
    try:
        server.start()          # so the first question's time does not include loading
        results = run(load(a.split), server)
        info, memory = server.info, _peak_memory_gb(server._process.pid) if server._process else None
    finally:
        server.stop()
    report = {"model": vars(info), "split": a.split, "peak_memory_gb": memory, "scores": score(results)}
    detail = [{"id": r["q"]["id"], "question": r["q"]["question"], "expected": [r["q"][k] for k in ("tool", "subject", "other", "period")],
               "got": [r["turn"].route.tool, r["turn"].subject and r["turn"].subject.value, r["other"], r["turn"].route.period] if r["turn"] else None,
               "route_ok": _route_ok(r), "answer": r["answer"].text, "written_by_model": r["answer"].written_by_model,
               "seconds": round(r["seconds"], 2)} for r in results]
    out = HERE / "results" / f"{info.name}-{a.split}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({**report, "answers": detail}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    print("Saved to", out)


if __name__ == "__main__":
    main()
