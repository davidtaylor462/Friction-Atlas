"""The real client, with the SDK call replaced."""

from contextlib import nullcontext
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from pydantic import BaseModel

from app.agents.client import AgentError, Claude


class Out(BaseModel):
    answer: str


def client_returning(result):
    sent = {}

    def stream(**kwargs):
        sent.update(kwargs)
        if isinstance(result, Exception):
            raise result
        return nullcontext(SimpleNamespace(get_final_message=lambda: result))

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    return Claude(fake, "claude-opus-5-6"), sent


def response(stop="end_turn", text='{"answer": "x"}'):
    usage = SimpleNamespace(
        input_tokens=3,
        output_tokens=2,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=None,
    )
    content = [SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, model="claude-opus-5-6")


def test_request_shape():
    claude, sent = client_returning(response())
    reply = claude.parse("a", "system", {"k": "</data>"}, Out, "low")
    assert (reply.data.answer, reply.input_tokens) == ("x", 3)
    assert sent["model"] == "claude-opus-5-6" and sent["fallbacks"] == "default"
    assert sent["betas"] == ["server-side-fallback-2026-07-01"]
    assert sent["output_config"]["effort"] == "low"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert '"k": "</data>"' in sent["messages"][0]["content"]


@pytest.mark.parametrize(
    "result",
    [
        response("refusal"),
        response("max_tokens"),
        response("schema_enforcement_failed"),
        response(text=""),
        ValueError("bad json"),
        anthropic.APIConnectionError(request=None),
    ],
)
def test_unusable_answers_raise(result):
    with pytest.raises(AgentError):
        client_returning(result)[0].parse("a", "s", {}, Out, "low")


def test_a_missing_credential_is_not_blamed_on_the_records():
    claude, _ = client_returning(TypeError("Could not resolve authentication method."))
    with pytest.raises(AgentError) as error:
        claude.parse("a", "s", {}, Out, "low")
    assert not error.value.splittable and "not configured" in str(error.value)


def test_a_connection_lost_mid_answer_is_a_readable_error():
    def stream(**_):
        raise httpx.ReadError("connection reset")

    claude = Claude(
        SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream))), "m"
    )
    with pytest.raises(AgentError, match="could not be reached"):
        claude.parse("analysis", "system", {}, Out, "low")
