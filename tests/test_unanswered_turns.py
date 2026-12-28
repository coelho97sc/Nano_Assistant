"""A reply that explains why there is no answer is not a finished job.

No key, no internet, a spent quota: the Brain says so in an ordinary reply, and
the turn ends well. Everything downstream read that as success, so the island
said "Pronto" and Nubi smiled at "o modelo local ainda não está disponível".
The real Brain decides here; only the providers are scripted.
"""
from __future__ import annotations

import asyncio

import pytest

from core import brain as brain_module, response_meta
from core.google_provider import GoogleAPIError

from tests.test_multi_provider import build_brain, google_call, google_text
from tests.test_provider_fallback import _Chunk, local_text, local_tool_call
from tests.test_provider_matrix import _UnreachableOllama, clean_cooldowns, collect  # noqa: F401 - autouse


def _offline(brain, monkeypatch):
    monkeypatch.setattr(brain, "_local_http_client", lambda **kw: _UnreachableOllama())
    return brain


def _cloud_refused(monkeypatch):
    return build_brain(monkeypatch, mode="CLOUD", preferred="google",
                       google_script=[GoogleAPIError(503, "transport: ConnectError")])


def _key_refused(monkeypatch):
    return build_brain(monkeypatch, preferred="google", google_script=[GoogleAPIError(401, "API key not valid")])


def _local_down(monkeypatch):
    return _offline(build_brain(monkeypatch, mode="LOCAL"), monkeypatch)


def _all_down(monkeypatch):
    failure = GoogleAPIError(503, "transport: ConnectError")
    return _offline(build_brain(monkeypatch, preferred="google", google_script=[failure], groq_script=[failure]), monkeypatch)


def _cloud_answers(monkeypatch):
    return build_brain(monkeypatch, preferred="google", google_script=[google_text("São 21:40.")])


def _other_cloud_answers(monkeypatch):
    return build_brain(monkeypatch, preferred="google", google_script=[GoogleAPIError(429, "quota")],
                       groq_script=[[_Chunk("São 21:40.")]])


def _local_answers(monkeypatch):
    return build_brain(monkeypatch, mode="LOCAL", ollama_script=[local_text("São 21:40.")])


def _local_leaked_a_tool_call(monkeypatch):
    return build_brain(monkeypatch, mode="LOCAL", ollama_script=[local_text('{"name": "pc", "arguments": {}}')])


def _too_many_steps(monkeypatch):
    monkeypatch.setattr(brain_module, "MAX_TOOL_ROUNDS", 2)
    return build_brain(monkeypatch, preferred="google",
                       google_script=[google_call("pc_volume_get", {})] * 2)


def _too_many_local_steps(monkeypatch):
    monkeypatch.setattr(brain_module, "MAX_TOOL_ROUNDS", 2)
    return build_brain(monkeypatch, mode="LOCAL", ollama_script=[local_tool_call("pc_volume_get", {})] * 2)


UNANSWERED = [_cloud_refused, _key_refused, _local_down, _all_down, _local_leaked_a_tool_call,
              _too_many_steps, _too_many_local_steps]
ANSWERED = [_cloud_answers, _other_cloud_answers, _local_answers]


@pytest.mark.parametrize("make", UNANSWERED + ANSWERED, ids=lambda make: make.__name__.strip("_"))
def test_the_brain_knows_whether_it_answered(monkeypatch, make):
    brain = make(monkeypatch)
    text = asyncio.run(collect(brain, "olá"))
    assert ("21:40" in text) is (make in ANSWERED), text
    assert response_meta.went_unanswered(brain.last_metadata) is (make in UNANSWERED)


@pytest.mark.parametrize("meta,expected", [
    (None, False), ({}, False), ({"provider": "groq"}, False),            # unknown is not a failure
    ({"provider_attempts": [], "direct_action": "set_reminder"}, False),  # NANO did it by itself
    ({"provider_attempts": []}, True),                                    # CLOUD, and no cloud to ask
    ({"provider_attempts": [{"provider": "ollama"}]}, False),             # asked, outcome not known
    ({"provider_attempts": [{"provider": "groq", "outcome": "AUTH_ERROR"}]}, True),
    ({"unanswered": "yes"}, False),
])
def test_only_what_is_known_counts_as_unanswered(meta, expected):
    assert response_meta.went_unanswered(meta) is expected


def test_the_fact_survives_being_stored_and_read_back():
    stored = response_meta.for_message({"provider": "google", "model": "m", "provider_attempts": []})
    assert stored["unanswered"] is True
    assert response_meta.for_message(stored)["unanswered"] is True
    assert "unanswered" not in response_meta.for_message(
        {"provider": "google", "model": "m", "provider_attempts": [{"provider": "google", "outcome": "ok"}]})


@pytest.fixture
def heard(monkeypatch):
    """What the page and the island are told by the real functions of main.py."""
    import core.main as main

    events: list[tuple] = []
    monkeypatch.setattr(main, "_notify_ui", lambda name, *args: events.append((name, *args)))
    monkeypatch.setattr(main, "_desktop_emit", lambda event, payload: events.append((event, payload)))
    monkeypatch.setattr(main, "_should_speak", lambda _source: False)
    return main, events


@pytest.mark.parametrize("make,phase", [(_local_down, "error"), (_cloud_refused, "error"), (_cloud_answers, "done")],
                         ids=["local-down", "cloud-refused", "answered"])
def test_a_typed_turn_tells_the_island_how_it_really_ended(monkeypatch, heard, make, phase):
    main, events = heard
    monkeypatch.setattr(main, "brain", make(monkeypatch))
    asyncio.run(main._process_message("m1", "olá"))
    assert [event[1]["phase"] for event in events if event[0] == "chat_activity"] == ["thinking", phase]
    end = next(event for event in events if event[0] == "on_stream_end")
    assert end[2]["ok"] is True, "the reply is shown as it always was"
    assert end[2]["meta"].get("unanswered", False) is (phase == "error")


def test_a_turn_that_broke_never_ends_on_pronto(heard):
    main, events = heard
    main._emit_stream_error("m1", "processing_error", "x")
    main._emit_stream_end("m1", {"msg_id": "m1", "text": "x", "ok": False, "error": "processing_error"})
    assert [event[1]["phase"] for event in events if event[0] == "chat_activity"] == ["error", "error"]


def test_a_question_back_is_not_announced_as_done(heard):
    main, events = heard
    question = {"question": "Qual delas?", "options": [{"label": "A", "reply": "A"}, {"label": "B", "reply": "B"}]}
    main._emit_stream_end("m1", {"msg_id": "m1", "text": "Qual delas?", "ok": True, "clarification": question})
    assert events[-1] == ("chat_activity", {"phase": "question"}), "and no window title leaves the app"


# ------------------------------------------------------------- spoken turns


def _heard_by_voice(brain):
    from tests.test_voice_tts import _TurnEngine, _turn_runtime

    return asyncio.run(_turn_runtime(_TurnEngine(), brain=brain).process_request("olá"))


class _SaysNothing:
    last_metadata = {"provider_attempts": [{"provider": "groq", "outcome": "ok"}]}

    async def chat(self, _text, **_kw):
        for token in ("_thinking_:...",):
            yield token


@pytest.mark.parametrize("make,answered", [(_local_down, False), (_cloud_answers, True), (lambda _m: _SaysNothing(), False)],
                         ids=["local-down", "answered", "empty-reply"])
def test_a_spoken_turn_knows_whether_it_was_answered(monkeypatch, make, answered):
    result = _heard_by_voice(make(monkeypatch))
    assert result["ok"] is True and result["response"]
    assert result["answered"] is answered


@pytest.mark.parametrize("result,answered", [
    ({"ok": True, "response": "x", "answered": True}, True),
    ({"ok": True, "response": "x", "answered": False}, False),
    # Conversation mode: the last reply is the one just heard. Silence ends it.
    ({"ok": True, "response": "x", "answered": True,
      "follow_ups": [{"ok": True, "response": "y", "answered": False}, {"ok": False, "cancelled": True}]}, False),
    ({"ok": False, "error": "voice_disabled"}, False),
])
def test_the_island_hears_about_the_reply_that_was_spoken(monkeypatch, heard, result, answered):
    """Not about whatever the Brain did last: a phone or typed turn can fail
    while this one is still being read aloud."""
    main, events = heard

    class Elsewhere:
        last_metadata = {"provider_attempts": [{"provider": "groq", "outcome": "AUTH_ERROR"}]}
        turn_clarification = None

    class Finished:
        def result(self):
            return result

    monkeypatch.setattr(main, "brain", Elsewhere())
    main._on_voice_turn_finished("ui", Finished())
    assert events == [("voice_turn_ended", events[0][1])] and events[0][1]["answered"] is answered


def test_the_page_is_told_with_the_exchange(heard):
    main, events = heard
    main._emit_voice_exchange("v1", "olá", "não consegui", False)
    assert events[-1] == ("on_voice_exchange", "v1", "olá", "não consegui", False)
