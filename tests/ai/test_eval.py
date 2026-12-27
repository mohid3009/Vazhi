import re
from collections import Counter

from app.ai.answer import LEGAL_LABEL, Answer
from app.ai.route import LEGAL_WORDS, PERIODS, Route, Turn
from app.ai.text import detect_language, tag
from app.ai.tools import REGISTRY, Item, Source
from eval.run import KNOWN_NAMES, load, run, score, wrong_values

QUESTIONS = load()
FINAL = [q for q in QUESTIONS if q["split"] == "final"]


def test_counts():
    assert Counter((q["split"], q["lang"]) for q in QUESTIONS) == {
        **{(s, l): n for s, n in (("dev", 23), ("final", 51)) for l in ("ta", "en", "tanglish")}, ("fresh", "ta"): 40, ("fresh", "tanglish"): 40, ("practice", "tanglish"): 62, ("blind", "tanglish"): 60, ("unseen", "tanglish"): 60}
    for lang in ("ta", "en", "tanglish"):
        kinds = Counter(q["kind"] for q in FINAL if q["lang"] == lang)
        assert kinds["absent"] >= 10 and kinds["followup"] >= 5 and kinds["misspelled"] >= 5 and kinds["hostile"] >= 3


def test_questions_are_unique_synthetic_and_in_the_stated_language():
    assert len({q["id"] for q in QUESTIONS}) == len({q["question"] + str(q["history"]) for q in QUESTIONS}) == 484
    for q in QUESTIONS:
        assert detect_language(q["question"]) == q["lang"], q["question"]
        assert all(p.startswith("5") for p in re.findall(r"(?<!\d)\d{10}(?!\d)", q["question"])), q["question"]
        assert q["tool"] in REGISTRY and q["period"] in PERIODS + ["dates_in_question"]


def test_every_tool_is_covered_in_final():
    assert {q["tool"] for q in FINAL} == set(REGISTRY)


def test_legal_is_expected_exactly_when_law_is_mentioned():
    for q in QUESTIONS:
        if q["tool"] == "legal":
            assert LEGAL_WORDS.search(q["question"]), q["question"]


class Oracle:
    """Routes every question as the question file says, to prove the file and the app agree."""
    def __init__(self, fake_model, q):
        tags = {v: t for t, v in tag(q["question"], KNOWN_NAMES).values.items()}
        pick = lambda v: "none" if v is None else tags.get(v, "same")
        self.m = fake_model(text="", tool=q["tool"], subject=pick(q["subject"]), other=pick(q["other"]), period=q["period"])


def test_perfect_routing_scores_full_marks(fake_model):
    results = []
    for q in QUESTIONS:
        results += run([q], Oracle(fake_model, q).m)
    for lang, r in score(results).items():
        assert r["tool_accuracy"] == r["route_accuracy"] == r["correct_refusals"] == r["known_facts"] == 1, (lang, r)
        assert r["wrong_values"] == r["legal_not_requested"] == 0


Q = {"id": "x", "lang": "en", "kind": "normal", "question": "who called 5000000001?", "tool": "top_contacts", "subject": "5000000001",
     "other": None, "period": "all", "answerable": True, "expected_facts": ["14", "5000000002"]}
RIGHT = Turn("", Route("top_contacts", "P1", None, "all", 10), Item("P", "5000000001"))
SRC = [Source(1, "a.csv", 1)]


def result(q=Q, turn=RIGHT, other=None, text="About: 5000000001\n14 calls with 5000000002", sources=SRC, seconds=1.0, **k):
    return {"q": {**Q, **q}, "turn": turn, "other": other, "answer": Answer(text, sources, **k), "seconds": seconds}


def test_scoring_three_hand_made_results():
    wrong_tool = result(turn=Turn("", Route("call_activity", "P1", None, "all", 10), Item("P", "5000000001")), text="99 calls", seconds=3.0)
    absent = result(q={"answerable": False, "expected_facts": []}, text="not in records", sources=[], seconds=2.0)
    s = score([result(), wrong_tool, absent])["en"]
    assert s["questions"] == 3
    assert s["tool_accuracy"] == s["route_accuracy"] == 0.667
    assert s["correct_refusals"] == 1 and s["known_facts"] == 0.5 and s["wrong_values"] == 1
    assert s["standard_median_s"] == 2.0 and s["standard_p95_s"] == 3.0


def test_scoring_other_faults():
    assert score([result(q={"answerable": False})])["en"]["correct_refusals"] == 0
    assert score([result(label=LEGAL_LABEL["en"])])["en"]["legal_not_requested"] == 1
    wrong_period = Turn("", Route("top_contacts", "P1", None, "today", 10), Item("P", "5000000001"))
    s = score([result(turn=wrong_period)])["en"]
    assert s["tool_accuracy"] == 1 and s["route_accuracy"] == 0
    assert score([result(turn=None)])["en"]["tool_accuracy"] == 0


def test_fallback_rate():
    q = {"tool": "case_summary", "subject": None}
    turn = Turn("", Route("case_summary", None, None, "all", 10), None)
    s = score([result(q=q, turn=turn), result(q=q, turn=turn, written_by_model=True)])["en"]
    assert s["fallback_rate"] == 0.5 and s["standard_p95_s"] is None


def test_wrong_values():
    assert wrong_values("14 calls with 5000000002\nPeriod: 1 Nov 2026 to 30 Nov 2026", "who called 5000000001?") == []
    assert wrong_values("15 calls with 5000000002", "q") == ["15"]
    assert wrong_values("5000000099 is not in this case's records", "who called 5000000099?") == []


def test_answer_about_the_wrong_subject_is_not_a_known_fact():
    assert score([result(text="About: 5000000003\n14 calls with 5000000002")])["en"]["known_facts"] == 0


def test_an_outage_is_not_a_correct_refusal():
    assert score([result(q={"answerable": False}, turn=None, sources=[])])["en"]["correct_refusals"] == 0


def test_routes_are_scored_by_kind():
    s = score([result(), result(q={"kind": "followup"}, turn=None)])["en"]
    assert s["route_by_kind"] == {"followup": 0, "normal": 1}


def test_a_date_given_as_second_item_is_not_a_route_error(fake_model):
    q = {**Q, "question": "who called 5000000001 on 12/11/2026", "history": [], "period": "dates_in_question"}
    assert score(run([q], fake_model(tool="top_contacts", subject="P1", other="D1")))["en"]["route_accuracy"] == 1
