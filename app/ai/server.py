"""Runs the local model (llama-server) as a private process and asks it for text.

It listens on this computer only, on a random port with a random key, and never
goes online. Every failure becomes ModelUnavailable, so callers handle one thing.
"""
import atexit
import hashlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

START_SECONDS = 90
RETRY_SECONDS = 300         # after a failed start, do not make every question wait again


class ModelUnavailable(Exception):
    pass


@dataclass(frozen=True)
class ModelInfo:
    name: str
    version: str
    sha256: str


# Ignore any system proxy: a question must never leave this computer.
_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ModelServer:
    def __init__(self, manifest_path: Path):
        self._path = Path(manifest_path)
        self._process: subprocess.Popen | None = None
        self._verified = False
        self._retry_at = 0.0
        self._url = self._key = ""
        self._lock = threading.RLock()      # one question at a time
        # ponytail: a hard kill of the app skips atexit and leaves llama-server behind (it unloads
        # after 5 idle minutes). Use a Windows job object if that matters.
        atexit.register(self.stop)

    @property
    def manifest(self) -> dict:
        try:
            m = json.loads(self._path.read_text(encoding="utf-8"))
            return {k: m[k] for k in ("name", "version", "sha256", "file", "runtime")}
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise ModelUnavailable("model manifest is missing or damaged") from e

    @property
    def info(self) -> ModelInfo:
        m = self.manifest
        return ModelInfo(m["name"], m["version"], m["sha256"])

    def command(self, port: int) -> list[str]:
        m, root = self.manifest, self._path.parent
        return [
            str(root / m["runtime"]), "--model", str(root / m["file"]),
            "--host", "127.0.0.1", "--port", str(port), "--offline", "--no-webui", "--log-disable",
            "--ctx-size", "4096", "--parallel", "1",
            "--cache-ram", "256",           # the default is 8192 MiB
            "--reasoning", "off",
            "--reasoning-budget", "0",      # "off" alone lets Gemma think now and then, which uses up the reply and returns nothing
            "--sleep-idle-seconds", "300",
        ]

    def _verify(self) -> None:
        m = self.manifest
        file = self._path.parent / m["file"]
        if not file.is_file():
            raise ModelUnavailable("model file is missing")
        with file.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != m["sha256"]:
                raise ModelUnavailable("model file does not match its recorded hash")
        self._verified = True

    def _alive(self) -> bool:
        process = self._process
        return process is not None and process.poll() is None

    def start(self) -> None:
        with self._lock:
            if self._alive():
                return
            if time.monotonic() < self._retry_at:
                raise ModelUnavailable("model failed to start recently")
            if not self._verified:
                self._verify()
            port = _free_port()
            self._url, self._key = f"http://127.0.0.1:{port}", secrets.token_urlsafe(32)
            try:
                self._process = subprocess.Popen(
                    self.command(port), env={**os.environ, "LLAMA_API_KEY": self._key},
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                raise ModelUnavailable("model program could not start") from e
            deadline = time.monotonic() + START_SECONDS
            while time.monotonic() < deadline and self._alive():
                if self.ready():
                    return
                time.sleep(0.1)
            self.stop()
            self._retry_at = time.monotonic() + RETRY_SECONDS
            raise ModelUnavailable("model did not become ready")

    def ready(self) -> bool:
        if not self._alive():
            return False
        try:
            with _http.open(self._url + "/health", timeout=2) as r:
                return r.status == 200
        except OSError:
            return False

    def stop(self) -> None:
        p, self._process = self._process, None
        if p and p.poll() is None:
            p.kill()
            p.wait(timeout=10)

    def complete(self, system: str, user: str, schema: dict | None, max_tokens: int, timeout: float = 60) -> str:
        # The first question after a start or a long pause also reads the instructions: 15 seconds on four slow cores.
        body: dict = {
            "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        with self._lock:
            for last_try in (False, True):
                self.start()
                try:
                    return self._post(body, timeout)
                except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as e:
                    if last_try or not self._just_died():
                        raise ModelUnavailable("model did not answer") from e
        raise AssertionError("unreachable")

    def _just_died(self) -> bool:
        process = self._process
        if process is None:         # stopped on purpose
            return False
        try:
            process.wait(timeout=0.5)     # the socket can close just before the process ends
            return True
        except subprocess.TimeoutExpired:
            return False

    def _post(self, body: dict, timeout: float) -> str:
        req = urllib.request.Request(
            self._url + "/v1/chat/completions", json.dumps(body).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        with _http.open(req, timeout=timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"]
