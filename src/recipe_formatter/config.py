"""Settings, all overridable with environment variables."""

from __future__ import annotations

import os
from pathlib import Path


def db_path() -> Path:
    return Path(os.environ.get("RF_DB", "recipes.db"))


def ollama_url() -> str:
    """Ollama base URL for AI parsing; empty string disables it."""
    return os.environ.get("RF_OLLAMA_URL", "http://192.168.50.64:11434")


def ollama_model() -> str:
    return os.environ.get("RF_OLLAMA_MODEL", "gpt-oss:20b")


def ollama_timeout() -> float:
    return float(os.environ.get("RF_OLLAMA_TIMEOUT", "120"))


def allowed_hosts() -> list[str]:
    """Host names the server answers to; blocks DNS-rebinding attacks from web pages.

    Comma-separated in RF_ALLOWED_HOSTS. Add your machine's LAN name or address to
    reach the app from other devices; "*" disables the check.
    """
    raw = os.environ.get("RF_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
    return [h.strip() for h in raw.split(",") if h.strip()]
