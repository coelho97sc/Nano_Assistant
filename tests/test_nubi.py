"""Nubi and the N, as rendered: one face, one size, six moods, and stillness.

The drawing itself is checked in electron/test/nubi.test.js and what the shell
sends the island in electron/test/mascot.test.js. Here the shipped bundle and
the real island page are driven in Chromium (electron/test/nubi-drive.js), and
the backend's half of "Reduzir animações" is checked at its source.
"""
from __future__ import annotations

import pytest

from core import main as nano_main
from tests.electron_harness import run_harness


@pytest.fixture(scope="module")
def nubi_report() -> dict:
    return run_harness("nubi-drive.js")


def _all_pass(report: dict, *needles: str, at_least: int = 1) -> None:
    steps = [step for step in report["steps"] if all(needle in step["label"] for needle in needles)]
    assert len(steps) >= at_least, f"only {len(steps)} driven steps match {needles}"
    failed = [f"{step['label']} — {step['detail']}" for step in steps if not step["pass"]]
    assert not failed, "\n".join(failed)


def test_switching_between_nubi_and_the_n_moves_nothing(nubi_report):
    _all_pass(nubi_report, "Nubi and the N take the same room", at_least=4)
    _all_pass(nubi_report, "switching to the N moves nothing", at_least=4)


def test_nubi_and_the_n_look_the_same_size(nubi_report):
    """Same square is not enough: the N used to fill two thirds of hers."""
    _all_pass(nubi_report, "look the same size", at_least=3)


def test_voice_mode_shows_a_face_and_words_for_every_phase(nubi_report):
    _all_pass(nubi_report, "voice mode, ", "face and the words", at_least=6)
    _all_pass(nubi_report, "stays in one place through the whole turn")


def test_the_chat_face_follows_the_turn_and_never_smiles_at_a_failure(nubi_report):
    _all_pass(nubi_report, "chat: ", at_least=8)
    _all_pass(nubi_report, "voice that is not ready has the problem face")
    _all_pass(nubi_report, "opened while an answer is on its way")
    _all_pass(nubi_report, 'a spoken "I cannot" has the problem face')


def test_she_moves_only_when_large_and_only_a_little(nubi_report):
    _all_pass(nubi_report, "one blink every nine seconds")
    _all_pass(nubi_report, "the small face never moves")
    _all_pass(nubi_report, "she is still", at_least=5)
    _all_pass(nubi_report, "only the mouth moves")


def test_reduced_motion_stills_the_app_and_the_island(nubi_report):
    _all_pass(nubi_report, 'with "Reduzir animações"', at_least=9)
    _all_pass(nubi_report, "without it, the open microphone still pulses")
    _all_pass(nubi_report, "when the system asks for less motion", at_least=2)


def test_she_has_an_outline_on_the_light_theme(nubi_report):
    _all_pass(nubi_report, "light theme")


def test_the_island_keeps_the_microphone_while_it_listens(nubi_report):
    """An open microphone is a privacy sign: no face ever stands in for it."""
    _all_pass(nubi_report, "listening shows the microphone", at_least=2)


def test_every_island_face_comes_with_its_state_in_words(nubi_report):
    _all_pass(nubi_report, "island, ", "with the state in words", at_least=4)


# ------------------------------------------- "Reduzir animações", at its source


def test_changing_reduced_motion_tells_the_island_at_once(monkeypatch):
    sent = []
    monkeypatch.setattr(nano_main, "_desktop_emit", lambda event, payload: sent.append((event, payload)))
    assert nano_main.update_setting("reduce_motion", True)["ok"]
    assert nano_main.update_setting("reduce_motion", False)["ok"]
    assert sent == [("ui_motion", {"reduceMotion": True}), ("ui_motion", {"reduceMotion": False})]


def test_a_refused_value_tells_the_island_nothing(monkeypatch):
    sent = []
    monkeypatch.setattr(nano_main, "_desktop_emit", lambda event, payload: sent.append((event, payload)))
    assert not nano_main.update_setting("reduce_motion", "sometimes")["ok"]
    assert sent == []
