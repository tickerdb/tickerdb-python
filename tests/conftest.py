"""Clients wired to a transport that records requests and answers from a queue."""

import json
from pathlib import Path

import httpx
import pytest

from tickerdb import AsyncTickerDB, TickerDB

ROOT = Path(__file__).resolve().parent.parent


class Recorder:
    """Records each request; answers with the next queued response, else a default one."""

    def __init__(self):
        self.requests = []
        self.queue = []
        self.default = {"ok": True}

    def add(self, payload, status=200, headers=None):
        self.queue.append((status, payload, headers or {}))
        return self

    def __call__(self, request):
        self.requests.append(request)
        status, payload, headers = self.queue.pop(0) if self.queue else (200, self.default, {})
        return httpx.Response(status, json=payload, headers=headers)

    @property
    def last(self):
        return self.requests[-1]

    def queries(self):
        return [dict(r.url.params) for r in self.requests]


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch, tmp_path):
    """Tests never see the developer's own key or key file, and never sleep."""
    monkeypatch.delenv("TICKERDB_API_KEY", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr("time.sleep", lambda seconds: None)


@pytest.fixture
def recorder():
    return Recorder()


@pytest.fixture
def db(recorder):
    client = TickerDB("tdb_test", transport=httpx.MockTransport(recorder))
    yield client
    client.close()


@pytest.fixture
def adb(recorder):
    return AsyncTickerDB("tdb_test", transport=httpx.MockTransport(recorder))


@pytest.fixture(scope="session")
def spec():
    return json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
