"""Tamil typed in English letters, read without the model."""
import pytest

from app.ai.route import route
from app.ai.tanglish import in_english, known, plain_tool
from app.ai.text import detect_language, tag
from app.ai.tools import REGISTRY
from eval.run import load


@pytest.mark.parametrize("words", ["yaaruku yaarukku yarukku yaruku", "adhigama athigama adigama", "panam pannam", "kaattu kattu katu", "maasam masam", "vazhakku valakku"])
def test_spellings_of_one_word_mean_the_same(words):
    meanings = {in_english(w) for w in words.split()}
    assert len(meanings) == 1 and not meanings & set(words.split())


def test_the_question_is_put_into_english_and_tags_stay():
    assert in_english("A1 la irundha panam yaaruku poi sendhuchu") == "A1 in was money to whom go reach"
    assert in_english("call pattern PAN card Murugan") == "call pattern PAN card Murugan"


@pytest.mark.parametrize("text", ["Where were all the calls from this bank account?", "Is any person common to both cases?", "Who paid the amount in May or March?", "Show the summary of the part payment"])
def test_english_is_not_taken_for_tamil(text):
    assert detect_language(text) == "en" and known(text.lower().split()) < 2


def test_plain_rules_never_contradict_the_practice_questions():
    for q in load():
        if q["lang"] == "tanglish" and q["split"] in ("dev", "practice", "blind", "unseen"):
            t = tag(q["question"], ["Murugan S"])
            kinds = "".join(x[0] for x in t.values if x[0] != "D") or ("" if not q["history"] else "A" if len(q["subject"]) > 10 else "P")
            assert plain_tool(in_english(t.text), kinds) in (None, q["tool"]), q["question"]


def test_every_rule_names_a_search():
    from app.ai.tanglish import _PLAIN
    assert {tool for tool, _, _ in _PLAIN} <= set(REGISTRY)


def test_plain_words_go_before_the_model_only_in_tanglish(fake_model):
    said = "5000000001 vera endha case la varudhu"
    r = route(tag(said), [], fake_model(tool="case_summary"))
    assert (r.tool, r.subject) == ("connections", "P1")
    assert route(tag("Is 5000000001 in another case?"), [], fake_model(tool="case_summary")).tool == "case_summary"
