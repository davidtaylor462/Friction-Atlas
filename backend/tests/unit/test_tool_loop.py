"""The investigator's loop, with the SDK call replaced."""

from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from app.agents.client import AgentError, Claude


class Out(BaseModel):
    answer: str


TOOLS = [{"name": "look", "input_schema": {"type": "object"}}]


def usage():
    return NS(
        input_tokens=2, output_tokens=1, cache_creation_input_tokens=3, cache_read_input_tokens=None
    )


def reply(*content, stop="tool_use"):
    return NS(content=list(content), stop_reason=stop, usage=usage(), model="m")


def use(i="t1", value="x"):
    return NS(type="tool_use", id=i, name="look", input={"q": value})


def text(value='{"answer": "done"}'):
    return NS(type="text", text=value)


def run(replies, handle=lambda name, args: f"saw {args['q']}", max_turns=5):
    sent = []

    def create(**kwargs):
        sent.append({**kwargs, "messages": list(kwargs["messages"])})
        return replies.pop(0) if replies else reply(use())

    def stream(**kwargs):
        final = create(**kwargs)
        return nullcontext(NS(get_final_message=lambda: final))

    claude = Claude(NS(beta=NS(messages=NS(stream=stream))), "m")
    result = claude.run_tools("a", "s", {"k": 1}, TOOLS, handle, Out, "high", max_turns)
    return result, sent


def test_runs_tools_and_replays_each_turn_unchanged():
    thinking, first = NS(type="thinking"), use()
    result, sent = run([reply(thinking, first), reply(text(), stop="end_turn")])
    assert result.data.answer == "done"
    assert (result.input_tokens, result.output_tokens) == (10, 2)
    assert sent[1]["messages"][1] == {"role": "assistant", "content": [thinking, first]}
    assert sent[1]["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "t1", "content": "saw x"}
    ]
    assert sent[0]["tools"] == TOOLS and sent[0]["fallbacks"] == "default"
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"
    assert sent[0]["system"] == sent[1]["system"]


def test_a_bad_tool_call_is_answered_with_an_error():
    def handle(name, args):
        raise ValueError("query is required")

    _, sent = run([reply(use()), reply(text(), stop="end_turn")], handle)
    (answer,) = sent[1]["messages"][2]["content"]
    assert answer["is_error"] and "query is required" in answer["content"]


def test_searching_forever_is_stopped():
    calls = []
    with pytest.raises(AgentError):
        run([], lambda *_: calls.append(1) or "r", max_turns=4)
    assert len(calls) == 2  # the turn before the last is told to answer instead


def test_work_from_a_model_that_declined_midway_is_dropped():
    fallback, kept = NS(type="fallback"), use("t2", "kept")
    declined = [NS(type="thinking"), use("t1", "dropped"), NS(type="text", text="partial")]
    seen = []
    _, sent = run(
        [reply(*declined, fallback, kept), reply(text(), stop="end_turn")],
        lambda name, args: seen.append(args["q"]) or "r",
    )
    assert seen == ["kept"]
    assert sent[1]["messages"][1]["content"] == [declined[2], fallback, kept]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_stops_raise(stop):
    with pytest.raises(AgentError):
        run([reply(text(), stop=stop)])


def test_an_answer_that_is_not_the_schema_raises():
    with pytest.raises(AgentError):
        run([reply(text("not json"), stop="end_turn")])


def test_long_answers_have_room_and_are_streamed():
    _, sent = run([reply(text(), stop="end_turn")])
    assert sent[0]["max_tokens"] >= 32_000
