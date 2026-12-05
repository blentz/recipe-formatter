from pathlib import Path

from recipe_formatter import config


def test_defaults(monkeypatch):
    for k in ("RF_DB", "RF_OLLAMA_URL", "RF_OLLAMA_MODEL", "RF_OLLAMA_TIMEOUT", "RF_ALLOWED_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    assert config.db_path() == Path("recipes.db")
    assert config.ollama_url() == "http://192.168.50.64:11434"
    assert config.ollama_model() == "gpt-oss:20b"
    assert config.ollama_timeout() == 120.0
    assert config.allowed_hosts() == ["localhost", "127.0.0.1", "[::1]"]


def test_overrides(monkeypatch):
    monkeypatch.setenv("RF_DB", "/x/y.db")
    monkeypatch.setenv("RF_OLLAMA_URL", "")
    assert config.db_path() == Path("/x/y.db") and config.ollama_url() == ""
    monkeypatch.setenv("RF_ALLOWED_HOSTS", " recipes.lan, 192.168.50.10 ,,")
    assert config.allowed_hosts() == ["recipes.lan", "192.168.50.10"]
