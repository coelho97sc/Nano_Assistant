"""Phase 0 of the 2026-12-23 visual audit: the theme, the words, the claims."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def main_module():
    import core.main as module
    return module


@pytest.fixture
def stored(main_module, monkeypatch):
    values: dict = {}
    monkeypatch.setattr(main_module.user_settings, "all_settings", lambda: dict(values))
    return values


# ── dark by default, without touching anybody's choice ────────────────────

def test_a_new_install_is_dark(main_module, stored):
    assert main_module.get_preferences()["theme"] == "dark"


@pytest.mark.parametrize("choice", ["light", "system", "dark"])
def test_a_theme_the_person_chose_stays(main_module, stored, choice):
    stored["theme"] = choice
    assert main_module.get_preferences()["theme"] == choice


# ── nothing says vision does not exist ────────────────────────────────────

def test_the_components_page_does_not_say_vision_is_not_implemented():
    pages = (ROOT / "frontend" / "components" / "Pages.tsx").read_text(encoding="utf-8")
    assert "Ainda não implementado" not in pages


def test_readiness_says_whether_screen_vision_is_on(main_module):
    assert main_module.get_system_readiness()["vision"]["screenEnabled"] is False


# ── one word for each thing ───────────────────────────────────────────────

def _shown_text() -> list[tuple[str, str]]:
    """Every sentence the interface can show: t()/tr() keys on both sides."""
    from core.locales.en import EN as BACKEND
    from tests.test_i18n import _frontend_keys
    return [("frontend", key) for key in _frontend_keys()] + [("backend", key) for key in BACKEND]


@pytest.mark.parametrize("word", [r"[Pp]rovedor", r"[Ff]ornecedor", r"[Aa]cção|[Aa]cções",
                                  r"[Ee]xacto", r"NO MATCH"])
def test_no_sentence_uses_the_old_word(word):
    found = [item for item in _shown_text() if re.search(word, item[1])]
    assert not found, found


def test_the_brand_is_always_written_in_capitals():
    # The spoken wake word stays "Nano": it is a word said aloud, not the mark.
    spoken = re.compile(r'(?:Ei|Hey),? Nano|["“]Nano["”]')
    found = [item for item in _shown_text() if re.search(r"\bNano\b", spoken.sub("", item[1]))]
    assert not found, found


def test_the_model_is_told_the_name_it_should_write():
    from core import brain
    assert "Nano" not in brain.NANO_PERSONA
