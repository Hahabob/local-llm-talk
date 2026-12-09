from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from localllm import llm


class M(BaseModel):
    x: int


def fake_chat(replies, calls):
    """A stand-in for ollama.chat that returns the given contents in order."""
    replies = iter(replies)

    def _chat(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content=next(replies)))

    return _chat


@pytest.fixture(autouse=True)
def model_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)


def test_ask_json_parses_valid_response(monkeypatch):
    calls = []
    monkeypatch.setattr(llm.ollama, "chat", fake_chat(['{"x": 1}'], calls))
    assert llm.ask_json("p", M).x == 1


def test_ask_json_retries_once_then_raises(monkeypatch):
    calls = []
    monkeypatch.setattr(llm.ollama, "chat", fake_chat(["nope", "nope"], calls))
    with pytest.raises(ValueError):
        llm.ask_json("p", M)
    assert len(calls) == 2


def test_ask_json_passes_num_ctx_and_temperature(monkeypatch):
    calls = []
    monkeypatch.setattr(llm.ollama, "chat", fake_chat(['{"x": 1}'], calls))
    llm.ask_json("p", M)
    assert calls[0]["options"] == {"num_ctx": 8192, "temperature": 0}
    assert calls[0]["model"] == "test-model"
    assert calls[0]["format"] == M.model_json_schema()


def test_connection_refused_becomes_ollama_unavailable(monkeypatch):
    def refuse(**kwargs):
        raise ConnectionError("Failed to connect to Ollama")

    monkeypatch.setattr(llm.ollama, "chat", refuse)
    with pytest.raises(llm.OllamaUnavailable) as err:
        llm.ask_json("p", M)
    assert str(err.value) == "Ollama isn't running — open the Ollama app and try again."


def test_friendly_main_prints_message_and_exits_1(capsys):
    def boom():
        raise llm.OllamaUnavailable()

    with pytest.raises(SystemExit) as exit_info:
        llm.friendly_main(boom)
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "Ollama isn't running" in err
    assert "Traceback" not in err


@pytest.mark.live
def test_ask_json_live(monkeypatch):
    from dotenv import dotenv_values

    model = dotenv_values().get("OLLAMA_MODEL")  # the autouse fixture overrides the env; read .env itself
    if not model:
        pytest.skip("set OLLAMA_MODEL in .env")
    monkeypatch.setenv("OLLAMA_MODEL", model)
    assert isinstance(llm.ask_json('Return {"x": 7}.', M).x, int)
