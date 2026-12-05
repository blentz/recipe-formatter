"""LLM parsing: transport errors, output validation, and fence stripping (no network)."""

import httpx
import pytest

from recipe_formatter import dsl, llm

SRC = "Ingredients\n1 egg\n1 cup milk\nInstructions\nWhisk the egg and milk.\n"
GOOD = "# Custard\nwhisk\n  1 egg\n  1 cup milk\n"


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    def raise_for_status(self):
        if self.status >= 400:
            raise httpx.HTTPStatusError("boom", request=httpx.Request("POST", "http://x"),
                                        response=httpx.Response(self.status))

    def json(self):
        return self.payload


@pytest.fixture
def reply(monkeypatch):
    """Make httpx.post return a canned chat reply; records the request payload."""
    sent = {}

    def install(content=None, status=200, payload=None, exc=None):
        def post(url, json, timeout):
            sent.update(url=url, json=json, timeout=timeout)
            if exc:
                raise exc
            return FakeResponse(payload if payload is not None else {"message": {"content": content}},
                                status)
        monkeypatch.setattr(llm.httpx, "post", post)
        return sent
    return install


def test_success_and_request_shape(reply):
    sent = reply(content="```\n" + GOOD + "```")
    recipe, structure = llm.parse_with_llm(SRC, url="http://host:1/", model="gpt-oss:20b")
    assert recipe.title == "Custard" and structure == GOOD
    assert sent["url"] == "http://host:1/api/chat"
    assert sent["json"]["think"] == "low"
    assert sent["json"]["messages"][-1]["content"] == SRC


def test_non_gpt_oss_model_disables_thinking(reply):
    sent = reply(content=GOOD)
    llm.parse_with_llm(SRC, url="http://h", model="qwen3:8b")
    assert sent["json"]["think"] is False


def test_uses_config_defaults(reply, monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "http://cfg:2")
    monkeypatch.setenv("RF_OLLAMA_MODEL", "m")
    monkeypatch.setenv("RF_OLLAMA_TIMEOUT", "7")
    sent = reply(content=GOOD)
    llm.parse_with_llm(SRC)
    assert sent["url"] == "http://cfg:2/api/chat" and sent["json"]["model"] == "m"
    assert sent["timeout"] == 7.0


def test_disabled_without_url(monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "")
    with pytest.raises(llm.LLMError, match="no Ollama URL"):
        llm.parse_with_llm(SRC)


@pytest.mark.parametrize("kwargs,match", [
    ({"exc": httpx.ConnectError("refused")}, "request failed"),
    ({"content": "x", "status": 500}, "request failed"),
    ({"payload": {"nope": 1}}, "request failed"),
    ({"content": "a\n    b\n  c\n"}, "did not parse"),
    ({"content": "# Only a title\n"}, "no ingredients"),
    ({"content": "whisk\n  1 egg\n"}, "1 ingredients"),
])
def test_failures(reply, kwargs, match):
    reply(**kwargs)
    with pytest.raises(llm.LLMError, match=match):
        llm.parse_with_llm(SRC, url="http://h")


def test_strip_fences_and_think_blocks():
    assert llm._strip_fences("<think>hmm</think>\n```text\nmix\n  a\n```\nbye") == "mix\n  a\n"
    assert llm._strip_fences("\n\nmix\n  a") == "mix\n  a\n"


def test_validate():
    llm.validate(dsl.parse(GOOD), SRC)
    with pytest.raises(llm.LLMError, match="repeats"):
        llm.validate(dsl.parse("a\n  1 egg\n  1 cup milk\nb\n  1 egg\n"), SRC)
    with pytest.raises(llm.LLMError, match="1 ingredients"):
        llm.validate(dsl.parse("whisk\n  1 egg\n"), SRC)
    # No recognisable ingredient list in the source: count isn't checked.
    llm.validate(dsl.parse("whisk\n  1 egg\n"), "just whisk an egg")


@pytest.fixture
def tags(monkeypatch):
    """Make httpx.get return a canned /api/tags reply; records the URL."""
    sent = {}

    def install(payload=None, status=200, exc=None):
        def get(url, timeout):
            sent.update(url=url, timeout=timeout)
            if exc:
                raise exc
            return FakeResponse(payload, status)
        monkeypatch.setattr(llm.httpx, "get", get)
        return sent
    return install


def test_list_models_sorted(tags):
    sent = tags({"models": [{"name": "qwen3:8b"}, {"name": "gpt-oss:20b"}]})
    assert llm.list_models("http://h:1/") == ["gpt-oss:20b", "qwen3:8b"]
    assert sent["url"] == "http://h:1/api/tags"


def test_list_models_uses_config_url(tags, monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "http://cfg:2")
    sent = tags({"models": []})
    assert llm.list_models() == []
    assert sent["url"] == "http://cfg:2/api/tags"


def test_list_models_disabled_without_url(monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "")
    with pytest.raises(llm.LLMError, match="no Ollama URL"):
        llm.list_models()


@pytest.mark.parametrize("kwargs", [
    {"exc": httpx.ConnectError("refused")},
    {"payload": {}, "status": 500},
    {"payload": {"nope": 1}},
    {"payload": {"models": [{"model": "x"}]}},
    {"payload": {"models": None}},
])
def test_list_models_failures(tags, kwargs):
    tags(**kwargs)
    with pytest.raises(llm.LLMError, match="could not list"):
        llm.list_models("http://h")
