"""The window is told how each action really ended, never that it worked.

Every action card in the chat used to turn into "✓" when the answer ended: the
engine knew that the person had said no, or that the application was not found,
and never said so. Here the real pieces run -- ``_process_message``, the Brain,
the guardrails, the permission manager and the executor -- and only the model
and the tools' handlers are scripted, so nothing touches this PC.
"""
from __future__ import annotations

import asyncio
import json

import pytest

import core.guardrails as guardrails_module
import core.main as main
from core import plugin_loader
from core.guardrails import GuardrailsEngine
from core.permission_manager import PermissionManager
from core.tool_execution import ToolExecutor
from tests.test_multi_provider import build_brain, google_text
from tests.test_provider_fallback import local_text
from tests.test_provider_matrix import clean_cooldowns  # noqa: F401 - autouse

SECRET = "sk-segredo-0000"
FREE = {"ok": True, "status": "read", "level": 40}


class Engine:
    """A Brain over a real executor, and a person who answers its approvals."""

    def __init__(self, monkeypatch, handlers: dict, says=None):
        self.guard = GuardrailsEngine()
        self.guard.set_confirm_callback(self.guard.request_from_ui)
        self.manager = PermissionManager()
        self.manager.async_confirmation_callback = \
            lambda action, args: self.guard.request_from_ui(action, {"tool": action})
        self.asked: list[str] = []
        self.says = says
        self.guard.add_confirm_listener(self._person)
        # Another test may have left its own plugins loaded; the CI shuffles them.
        plugin_loader.load_all_plugins()
        self.executor = ToolExecutor(permission_manager=self.manager)
        self.executor.register_plugin_tools()
        for name, handler in handlers.items():
            # The real entry -- capability, risk, whether it asks -- with a
            # handler that touches nothing and takes no arguments.
            entry = {**self.executor.registry[name], "handler": handler}
            if name.startswith("pc_"):
                entry["input_schema"] = {"type": "object", "properties": {}}
            self.executor.registry[name] = entry
        self.monkeypatch = monkeypatch

    def _person(self, phase, request_id, _message, _meta) -> bool:
        if phase == "request":
            self.asked.append(request_id)
            # A person answers after the card is up, never while it is drawn.
            asyncio.get_running_loop().call_soon(self._answer, request_id)
        return True

    def _answer(self, request_id: str) -> None:
        answer = self.says(self) if callable(self.says) else self.says
        if answer is not None:
            self.guard.resolve_confirmation(request_id, answer)

    def turn(self, *rounds, local=None, text="faz isso", answer="Pronto, vê acima."):
        """One typed message; returns the ``on_stream_end`` payload."""
        script = [("", [(name, args) for name, args in calls]) for calls in rounds]
        brain = build_brain(self.monkeypatch, preferred="google", executor=self.executor,
                            mode="LOCAL" if local else "AUTO",
                            google_script=[*script, google_text(answer)], ollama_script=local)
        brain.guardrails = self.guard
        events: list[tuple] = []
        self.monkeypatch.setattr(main, "brain", brain)
        self.monkeypatch.setattr(main, "_notify_ui", lambda name, *args: events.append((name, *args)))
        self.monkeypatch.setattr(main, "_desktop_emit", lambda *_a: None)
        self.monkeypatch.setattr(main, "_should_speak", lambda _source: False)
        asyncio.run(main._process_message(text, "m1"))
        self.events, self.brain = events, brain
        return next(event[2] for event in events if event[0] == "on_stream_end")


def endings(end: dict) -> list[tuple[str, str]]:
    return [(entry["name"], entry["ending"]) for entry in end.get("actions") or []]


def _not_found(_args):
    return {"ok": False, "status": "not_found", "message": f"Não encontrei ({SECRET})."}


def _crashes(_args):
    raise RuntimeError(f"C:\\Users\\alguem\\{SECRET}")


@pytest.fixture
def engine(monkeypatch):
    return lambda handlers, says=None: Engine(monkeypatch, handlers, says)


def test_each_action_says_how_it_really_ended(engine):
    end = engine({"pc_volume_get": lambda _a: FREE, "pc_app_launch": _not_found,
                  "pc_media_control": _crashes}).turn(
        [("pc_volume_get", {}), ("pc_app_launch", {}), ("pc_media_control", {})], [("nao_existe", {})])
    assert endings(end) == [("pc_volume_get", "ok"), ("pc_app_launch", "failed"),
                            ("pc_media_control", "failed"), ("nao_existe", "failed")]


def test_a_person_who_says_no_is_not_a_failure(engine):
    e = engine({"pc_session_lock": lambda _a: {"ok": True}}, says=False)
    assert endings(e.turn([("pc_session_lock", {})])) == [("pc_session_lock", "refused")]
    assert len(e.asked) == 1


@pytest.mark.parametrize("screen", ["pc", "phone"])
def test_the_no_is_heard_from_the_window_and_from_the_phone(monkeypatch, screen):
    """The product's own wiring: main's guardrails, main's permission manager."""
    from core import main_phone

    def say_no(request_id):
        answer = main.confirm_action if screen == "pc" else main_phone._m_confirm
        assert answer(request_id, False) == {"ok": True}

    def shown(phase, request_id, _message, _meta):
        if phase == "request":
            asyncio.get_running_loop().call_soon(say_no, request_id)
        return True

    e = Engine(monkeypatch, {"pc_session_lock": lambda _a: {"ok": True}})
    e.guard, e.executor.permission_manager = main.guardrails, main.permission_manager
    main.guardrails.add_confirm_listener(shown)
    try:
        end = e.turn([("pc_session_lock", {})])
    finally:
        main.guardrails.remove_confirm_listener(shown)
    assert endings(end) == [("pc_session_lock", "refused")]


def test_a_person_who_says_yes_sees_it_done(engine):
    e = engine({"pc_session_lock": lambda _a: {"ok": True}}, says=True)
    assert endings(e.turn([("pc_session_lock", {})])) == [("pc_session_lock", "ok")]


def test_an_approval_nobody_answered_is_cancelled_not_refused(engine, monkeypatch):
    """Nobody said no: the card must not say that the person did."""
    class Impatient:
        def __getattr__(self, name):
            return getattr(asyncio, name)

        @staticmethod
        def wait_for(future, timeout):
            return asyncio.wait_for(future, 0.05)

    monkeypatch.setattr(guardrails_module, "asyncio", Impatient())
    e = engine({"pc_session_lock": lambda _a: {"ok": True}}, says=None)
    assert endings(e.turn([("pc_session_lock", {})])) == [("pc_session_lock", "cancelled")]
    assert len(e.asked) == 1


def test_the_emergency_stop_cancels(engine):
    e = engine({"pc_volume_get": lambda _a: FREE})
    e.manager.set_emergency_stop(True)
    assert endings(e.turn([("pc_volume_get", {})])) == [("pc_volume_get", "cancelled")]


def test_a_stop_pressed_while_the_card_is_open_cancels_even_after_a_yes(engine):
    def stop_then_yes(e):
        e.manager.set_emergency_stop(True)
        return True
    e = engine({"pc_session_lock": lambda _a: {"ok": True}}, says=stop_then_yes)
    assert endings(e.turn([("pc_session_lock", {})])) == [("pc_session_lock", "cancelled")]


def test_what_nano_never_does_is_blocked_and_nobody_was_asked(engine):
    e = engine({"pc_volume_get": lambda _a: {"ok": False, "status": "blocked", "error": "blocked"}})
    end = e.turn([("shell.execute", {"command": "dir"})], [("pc_volume_get", {})],
                 [("filesystem.delete_path", {"path": "C:\\Windows\\System32"})])
    assert endings(end) == [("shell.execute", "blocked"), ("pc_volume_get", "blocked"),
                            ("filesystem.delete_path", "blocked")]
    assert e.asked == []


def test_two_calls_side_by_side_each_keep_their_own_answer(engine):
    """Both cards are open at once; one yes and one no must not be swapped."""
    ran: list[str] = []
    answers = iter([True, False])
    e = engine({name: (lambda _a, name=name: ran.append(name) or {"ok": True})
                for name in ("pc_session_lock", "pc_clipboard_read")}, says=lambda _e: next(answers))
    end = e.turn([("pc_session_lock", {}), ("pc_clipboard_read", {})])
    assert len(e.asked) == 2 and len(ran) == 1
    assert dict(endings(end)) == {name: "ok" if name in ran else "refused"
                                  for name in ("pc_session_lock", "pc_clipboard_read")}


def test_the_same_call_twice_in_one_round_ends_the_way_the_first_did(engine):
    """The twin waits for the first call instead of asking again: one no, and
    not a "blocked" beside it."""
    e = engine({"pc_session_lock": lambda _a: {"ok": True}}, says=False)
    end = e.turn([("pc_session_lock", {}), ("pc_session_lock", {})])
    assert len(e.asked) == 1
    assert {ending for _name, ending in endings(end)} == {"refused"}


def test_the_same_action_twice_keeps_its_failure(engine):
    results = iter([{"ok": False, "status": "not_found"}, {"ok": True}])
    end = engine({"pc_app_launch": lambda _a: next(results)}).turn(
        [("pc_app_launch", {})], [("pc_app_launch", {})])
    assert endings(end) == [("pc_app_launch", "failed"), ("pc_app_launch", "ok")]


def test_a_question_back_is_not_a_failure(engine):
    windows = [{"window_id": n, "title": f"Doc {n}", "process": "word"} for n in (1, 2)]
    end = engine({"pc_window_focus": lambda _a: {"ok": False, "status": "ambiguous", "candidates": windows,
                                                 "message": "Qual delas?"}}).turn([("pc_window_focus", {})])
    assert end["clarification"]["tool"] == "pc_window_focus"
    assert endings(end) == [("pc_window_focus", "choice")]


def test_the_local_model_tells_it_too(engine):
    calls = [{"function": {"name": name, "arguments": {}}} for name in ("pc_volume_get", "pc_app_launch")]
    end = engine({"pc_volume_get": lambda _a: FREE, "pc_app_launch": _not_found}).turn(
        local=[{"message": {"role": "assistant", "content": "", "tool_calls": calls}}, local_text("Já vi.")])
    assert endings(end) == [("pc_volume_get", "ok"), ("pc_app_launch", "failed")]


def _plan(*tools):
    return ("task_plan", {"goal": "preparar", "steps": [{"tool": t, "args": {}, "label": t} for t in tools]})


@pytest.mark.parametrize("says,steps,expected", [
    (None, ("pc_volume_get", "pc_volume_get"), "ok"),
    (None, ("pc_volume_get", "pc_app_launch"), "failed"),
    (False, ("pc_volume_get", "pc_session_lock"), "refused"),
])
def test_a_plan_never_says_done_over_a_step_that_was_not(engine, says, steps, expected):
    from plugins import task_plan
    e = engine({"pc_volume_get": lambda _a: FREE, "pc_app_launch": _not_found,
                "pc_session_lock": lambda _a: {"ok": True}, "task_plan": task_plan.task_plan}, says=says)
    assert endings(e.turn([_plan(*steps)])) == [("task_plan", expected)]


@pytest.mark.parametrize("handler,expected", [
    (lambda _a: {"success": True, "id": "1", "text": "beber água"}, "ok"),
    (lambda _a: {"success": False, "error": "disk"}, "failed"),
])
def test_a_reminder_made_without_a_model_says_it_too(engine, handler, expected):
    e = engine({"set_reminder": handler})
    end = e.turn(text="lembra-me daqui a 10 minutos de beber água")
    assert endings(end) == [("set_reminder", expected)]


@pytest.mark.parametrize("tool,expected", [("pc_volume_get", "ok"), ("pc_app_launch", "failed")])
def test_a_routine_said_out_loud_says_it_too(engine, monkeypatch, tool, expected):
    """Its card carries the routine's own name, split at commas as the window does."""
    from core import protocols, work_modes

    async def run(_protocol, _executor, *, call=None, status=None):
        result = await call(tool, {})
        ok = work_modes.task_runner.succeeded(result) if hasattr(work_modes, "task_runner") else bool(result.get("success"))
        return {"ok": True, "message": "Boa noite.", "plan_steps": [{"tool": tool, "args": {}}],
                "steps": [{"label": tool, "ok": ok, "status": "ok" if ok else "failed"}]}

    monkeypatch.setattr(protocols, "run", run)
    monkeypatch.setattr("core.brain.Brain._protocol_for", lambda _self, _text: {"id": "p", "name": "Boa noite, NANO"})
    end = engine({"pc_volume_get": lambda _a: FREE, "pc_app_launch": _not_found}).turn(text="boa noite")
    assert endings(end) == [("Boa noite", expected), ("NANO", expected)]


def test_an_answer_that_breaks_still_tells_what_had_ended(engine, monkeypatch):
    """The next model step blows up: what ran before it did run, and is said."""
    async def breaks(self, *_a, **_k):
        if self.conversation[-1].get("role") == "tool":
            raise RuntimeError(SECRET)
            yield  # pragma: no cover
        async for piece in real(self, *_a, **_k):
            yield piece

    from core.brain import Brain
    real = Brain._cloud_round
    monkeypatch.setattr(Brain, "_cloud_round", breaks)
    monkeypatch.setattr(Brain, "_handle_provider_failure", None)      # nobody left to answer
    end = engine({"pc_volume_get": lambda _a: FREE}).turn([("pc_volume_get", {})])
    assert end["ok"] is False
    assert endings(end) == [("pc_volume_get", "ok")]


def test_a_turn_without_actions_carries_nothing_new(engine):
    end = engine({}).turn()
    assert "actions" not in end


def test_a_turn_does_not_inherit_the_endings_of_the_one_before(engine):
    e = engine({"pc_volume_get": lambda _a: FREE})
    e.turn([("pc_volume_get", {})])
    monkeypatch, brain = e.monkeypatch, e.brain
    brain.google_client._script = [google_text("olá")]
    monkeypatch.setattr(main, "brain", brain)
    e.events.clear()
    asyncio.run(main._process_message("olá", "m2"))
    assert "actions" not in next(event[2] for event in e.events if event[0] == "on_stream_end")


def test_only_fixed_words_travel_never_what_the_tool_said(engine):
    e = engine({"pc_app_launch": _not_found, "pc_media_control": _crashes})
    end = e.turn([("pc_app_launch", {}), ("pc_media_control", {})])
    from core import response_meta
    assert all(set(entry) == {"name", "ending"} and entry["ending"] in response_meta.ACTION_ENDINGS
               for entry in end["actions"])
    assert SECRET not in json.dumps(end["actions"])


def test_the_words_are_a_closed_set():
    from core import response_meta
    assert response_meta.actions_for_window([
        {"name": "a", "ending": "ok"}, {"name": "b", "ending": "C:\\x"}, {"name": "", "ending": "ok"},
        {"name": "c"}, "lixo", {"name": "d", "ending": "failed", "args": SECRET},
    ]) == [{"name": "a", "ending": "ok"}, {"name": "d", "ending": "failed"}]


def test_nothing_new_is_written_to_the_conversation(engine, monkeypatch):
    """Old conversations and the phone's app read the row as it always was."""
    stored: list[dict] = []
    monkeypatch.setattr(main.memory_stack, "record_assistant_message",
                        lambda _text, **kw: stored.append(kw.get("metadata") or {}))
    monkeypatch.setattr(main.memory, "save_message", lambda *_a: stored.append({}))
    engine({"pc_volume_get": lambda _a: FREE}).turn([("pc_volume_get", {})])
    assert stored and all("actions" not in meta for meta in stored)
