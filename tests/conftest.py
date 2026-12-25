import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fake_openrouter  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No real keys, network or project files in tests."""
    monkeypatch.setattr("agent.config.load_env", lambda: None)
    for name in ("OPENROUTER_API_KEY", "LANGSMITH_API_KEY", "OPENROUTER_FALLBACK_MODEL", "AGENT_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def server(monkeypatch):
    running = fake_openrouter.start()
    fake_openrouter.Handler.mode = "ok"
    fake_openrouter.Handler.seen = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.setenv("OPENROUTER_BASE_URL", f"http://127.0.0.1:{running.server_port}/api/v1")
    monkeypatch.setenv("OPENROUTER_MODEL", "fake/paid:free")
    monkeypatch.setenv("NEWS_SOURCE", "file")
    monkeypatch.setenv("NEWS_FILE", str(FIXTURES / "fictional_news.json"))
    yield fake_openrouter.Handler
    running.shutdown()
    running.server_close()
