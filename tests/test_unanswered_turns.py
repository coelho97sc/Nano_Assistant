"""A reply that explains why there is no answer is not a finished job.

No key, no internet, a spent quota: the Brain says so in an ordinary reply, and
the turn ends well. Everything downstream read that as success, so the island
said "Pronto" and Nubi smiled at "o modelo local ainda não está disponível".
The real Brain decides here; only the providers are scripted.
"""
from __future__ import annotations

import asyncio

import pytest

from core import response_meta
from core.google_provider import GoogleAPIError

from tests.test_multi_provider import build_brain, google_text
from tests.test_provider_fallback import _Chunk, local_text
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


UNANSWERED = [_cloud_refused, _key_refused, _local_down, _all_down]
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


@pytest.mark.parametrize("make,answered", [(_local_down, False), (_cloud_answers, True)], ids=["local-down", "answered"])
def test_a_spoken_turn_says_whether_it_was_answered(monkeypatch, heard, make, answered):
    main, events = heard
    brain = make(monkeypatch)
    asyncio.run(collect(brain, "olá"))
    monkeypatch.setattr(main, "brain", brain)

    class Finished:
        def result(self):
            return {"ok": True, "spoken": True}

    main._on_voice_turn_finished("ui", Finished())
    main._emit_voice_exchange("v1", "olá", "resposta")
    assert events[0][0] == "voice_turn_ended" and events[0][1]["answered"] is answered
    assert events[-1] == ("on_voice_exchange", "v1", "olá", "resposta", answered)
