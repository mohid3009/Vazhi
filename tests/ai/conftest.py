import json

import pytest

from app.ai import memory
from app.ai.tools import REGISTRY
from eval import fakes

from app.ai.server import ModelInfo, ModelUnavailable


class FakeModel:
    """Answers routing calls from `route`, and writing calls from `text`."""
    info = ModelInfo("fake", "1", "0" * 64)

    def __init__(self, raw=None, text=None, **route):
        self.raw, self.text, self.calls = raw, text, []
        self.route = {"tool": "clarify", "subject": "none", "other": "none", "period": "all", "limit": 10, **route}

    def complete(self, system, user, schema, max_tokens, timeout=20):
        self.calls.append((system, user, schema))
        if self.raw is not None:
            return self.raw
        if schema["type"] == "string":
            return json.dumps(" ".join(map(str, self.route.values())))
        return json.dumps({"text": self.text or ""})

    def ready(self):
        return True

    @property
    def everything_sent(self):
        return "\n".join(s + "\n" + u + "\n" + json.dumps(sc, ensure_ascii=False) for s, u, sc in self.calls)


class DeadModel:
    info = ModelInfo("fake", "1", "0" * 64)

    def ready(self):
        return False

    def complete(self, *a, **k):
        raise ModelUnavailable("down")


class MemoryStore:
    def __init__(self, names=()):
        self.names, self.saved_turns, self.messages, self.audits = names, {}, [], []

    def known_names(self, case_id):
        return self.names

    def turns(self, case_id, user_id):
        return self.saved_turns.get((case_id, user_id), [])

    def memory(self, case_id, user_id):
        return memory.fold(None, self.turns(case_id, user_id)[:-4])

    def save_turn(self, case_id, user_id, turn):
        self.saved_turns.setdefault((case_id, user_id), []).append(turn)

    def save_message(self, case_id, user_id, role, text, tool=None, answer=None):
        self.messages.append((case_id, user_id, role, text))

    def audit(self, case_id, user_id, action, files, model):
        self.audits.append((case_id, user_id, action, files, model))


@pytest.fixture
def fake_model():
    return FakeModel


@pytest.fixture
def dead_model():
    return DeadModel()


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch):
    for name, tool in fakes.tools().items():
        monkeypatch.setitem(REGISTRY, name, tool)
