import hashlib
import io
import json
import struct
import sys
import threading
import time
import wave

import pytest

from app.ai.server import ModelServer, ModelUnavailable, NotHeard

# A stand-in for llama-server, run as a real process. MODE: ok | hangs | dies | dies_once
FAKE = r"""
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
port, mode, flag = int(sys.argv[1]), sys.argv[2], sys.argv[3]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.out(200, {"status": "ok"})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]: return self.out(401, {})
        if mode == "hangs": time.sleep(5)
        if mode == "dies": os._exit(1)
        if mode == "dies_once" and not os.path.exists(flag): open(flag, "w").close(); os._exit(1)
        self.out(200, {"choices": [{"message": {"content": json.dumps(body)}}]})
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


@pytest.fixture
def manifest(tmp_path):
    (tmp_path / "m.gguf").write_bytes(b"model")
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps({
        "name": "test", "version": "1.0", "base_model": "x", "licence": "x", "source": "x",
        "file": "m.gguf", "sha256": hashlib.sha256(b"model").hexdigest(), "runtime": "llama-server.exe",
    }))
    return p


@pytest.fixture
def fake_server(manifest, tmp_path):
    made = []

    def make(mode):
        class Fake(ModelServer):
            def command(self, port):
                return [sys.executable, "-c", FAKE, str(port), mode, str(tmp_path / "flag")]
        s = Fake(manifest)
        made.append(s)
        return s
    yield make
    for s in made:
        s.stop()


def test_wrong_hash_refuses_to_start(manifest):
    (manifest.parent / "m.gguf").write_bytes(b"tampered")
    with pytest.raises(ModelUnavailable, match="hash"):
        ModelServer(manifest).start()


def test_missing_model_or_runtime_is_model_unavailable(manifest):
    with pytest.raises(ModelUnavailable):
        ModelServer(manifest).start()          # no llama-server.exe there
    (manifest.parent / "m.gguf").unlink()
    with pytest.raises(ModelUnavailable, match="missing"):
        ModelServer(manifest).start()


def test_missing_manifest_is_model_unavailable(tmp_path):
    with pytest.raises(ModelUnavailable):
        ModelServer(tmp_path / "nothing.json").start()


@pytest.mark.parametrize("fault", ["hangs", "dies"])
def test_faults_raise_model_unavailable(fake_server, fault):
    s = fake_server(fault)
    s.start()
    with pytest.raises(ModelUnavailable):
        s.complete("s", "u", None, 10, timeout=0.5)


def test_restarts_once_after_a_crash(fake_server):
    s = fake_server("dies_once")
    s.start()
    assert json.loads(s.complete("s", "u", None, 10))["max_tokens"] == 10


def test_request_shape(fake_server):
    s = fake_server("ok")
    body = json.loads(s.complete("sys", "usr", {"type": "object"}, 80))     # starts by itself
    assert body["temperature"] == 0
    assert body["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]
    assert body["response_format"] == {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": {"type": "object"}}}


def test_proxy_settings_are_ignored(fake_server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    assert fake_server("ok").complete("s", "u", None, 5)


def test_stop_ends_the_process(fake_server):
    s = fake_server("ok")
    s.start()
    assert s.ready()
    s.stop()
    time.sleep(0.1)
    assert not s.ready()


def test_command_is_locked_down(manifest):
    cmd = ModelServer(manifest).command(port=9000)
    for flag in ["--offline", "--no-webui", "--log-disable"]:
        assert flag in cmd
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert cmd[cmd.index("--cache-ram") + 1] == "256"
    assert cmd[cmd.index("--reasoning") + 1] == "off"
    assert cmd[cmd.index("--reasoning-budget") + 1] == "0"      # without it, some questions got an empty reply
    assert "--api-key" not in cmd


def test_failed_start_is_not_repeated_at_once(fake_server, monkeypatch):
    monkeypatch.setattr("app.ai.server.START_SECONDS", 0)
    s = fake_server("ok")
    with pytest.raises(ModelUnavailable, match="ready"):
        s.start()
    monkeypatch.setattr("app.ai.server.START_SECONDS", 30)
    with pytest.raises(ModelUnavailable, match="recently"):
        s.start()


def test_stop_during_a_question_is_model_unavailable(fake_server):
    s = fake_server("hangs")
    s.start()
    threading.Timer(0.5, s.stop).start()
    with pytest.raises(ModelUnavailable):
        s.complete("s", "u", None, 5)


def sound(seconds=1.0, level=8000, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", level if i % 40 < 20 else -level) for i in range(int(seconds * rate))))
    return out.getvalue()


@pytest.fixture
def hearing(fake_server, manifest, tmp_path):
    (tmp_path / "ear.gguf").write_bytes(b"ear")
    m = json.loads(manifest.read_text()) | {"speech": {"file": "ear.gguf", "sha256": hashlib.sha256(b"ear").hexdigest()}}
    manifest.write_text(json.dumps(m))
    return fake_server("ok")


def test_speech_part_is_loaded_only_when_somebody_speaks(hearing, manifest, monkeypatch):
    s = ModelServer(manifest)
    assert "--mmproj" not in s.command(1) and s.hears
    s._speech = True
    assert s.command(1)[-2:] == ["--mmproj", str(manifest.parent / "ear.gguf")]
    hearing.start()
    first = hearing._process
    monkeypatch.setattr(hearing, "complete", lambda system, user, schema, n: " Where did \n the money go? ")
    assert hearing.transcribe(sound(), "en") == "Where did the money go?" and hearing._process is not first and hearing.ready()
    second = hearing._process
    hearing.transcribe(sound(), "ta")
    assert hearing._process is second


@pytest.mark.parametrize("bad", [b"", b"RIFFxxxx", sound(0.1), sound(level=20), sound(32), sound(rate=8000)])
def test_silence_and_wrong_sound_never_reach_the_model(hearing, bad):
    with pytest.raises(NotHeard):
        hearing.transcribe(bad, "en")
    assert hearing._process is None


@pytest.mark.parametrize("text", ["", "...", "How is 5" + "0" * 40, "the call " * 20])
def test_a_model_that_runs_on_is_not_believed(hearing, monkeypatch, text):
    monkeypatch.setattr(hearing, "complete", lambda *a: text)
    with pytest.raises(NotHeard):
        hearing.transcribe(sound(), "en")


def test_typed_questions_go_on_when_the_speech_file_is_damaged(hearing, tmp_path):
    (tmp_path / "ear.gguf").write_bytes(b"other")
    with pytest.raises(ModelUnavailable):
        hearing.transcribe(sound(), "en")
    assert hearing.complete("s", "u", None, 5)


def test_info(manifest):
    i = ModelServer(manifest).info
    assert (i.name, i.version, len(i.sha256)) == ("test", "1.0", 64)
