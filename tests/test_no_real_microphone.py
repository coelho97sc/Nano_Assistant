"""The suite must never record from the microphone of the PC that runs it.

One voice-turn test did, on every run on a PC with pyaudio installed (found
2026-12-28). tests/conftest.py now guards every test; these prove the guard.
"""
from __future__ import annotations

import importlib.machinery
import sys
import types

import pytest


def _fake_library(monkeypatch, opened):
    """A stand-in for the installed pyaudio: same module name, no hardware."""
    library = types.ModuleType("pyaudio")
    library.paInt16 = 8
    library.__spec__ = importlib.machinery.ModuleSpec("pyaudio", None)

    class Stream:
        def read(self, n, exception_on_overflow=True):
            return b"\0\0" * n

        def stop_stream(self):
            pass

        def close(self):
            pass

    class PyAudio:
        def open(self, **kwargs):
            opened.append(kwargs)
            return Stream()

        def terminate(self):
            pass

    PyAudio.__module__ = "pyaudio"
    library.PyAudio = PyAudio
    monkeypatch.setitem(sys.modules, "pyaudio", library)
    return library


def test_recording_is_refused_before_the_device_opens(monkeypatch):
    from core.voice import AudioInputProvider, ProviderError

    opened: list = []
    _fake_library(monkeypatch, opened)
    provider = AudioInputProvider({})
    provider._available = True
    cells = provider._open_input.__func__.__closure__ or ()
    attempts = next((c.cell_contents for c in cells if isinstance(c.cell_contents, list)), [])
    try:
        with pytest.raises(ProviderError):
            provider.capture_utterance()
        assert opened == [], "the real microphone was opened"
        assert attempts, "the attempt was not noted, so it could not fail the test"
    finally:
        attempts.clear()   # this test asks for it on purpose
