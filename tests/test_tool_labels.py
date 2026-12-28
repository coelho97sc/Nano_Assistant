"""Every action NANO can run has a plain name, for the chat and the island.

The table is electron/lib/tool-labels.json: the island requires it and the
frontend bundles it. A tool added without an entry would show its internal
id again ("pc_storage_info"), so this fails first.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core import plugin_loader

ROOT = Path(__file__).resolve().parent.parent
LABELS = json.loads((ROOT / "electron" / "lib" / "tool-labels.json").read_text(encoding="utf-8"))


def _tool_names() -> set[str]:
    plugin_loader.load_all_plugins()
    names = {tool["function"]["name"] for tool in plugin_loader.get_all_tools()}
    # The built-ins the executor registers itself, without building one.
    source = (ROOT / "core" / "tool_execution.py").read_text(encoding="utf-8")
    names |= set(re.findall(r'self\.register_tool\(\s*"([a-z_.]+)"', source))
    return names


def test_every_tool_has_a_plain_name():
    names = _tool_names()
    assert len(names) > 100, "the registry was not read"
    missing = sorted(names - set(LABELS))
    assert not missing, f"no entry in electron/lib/tool-labels.json for: {missing}"


def test_every_name_is_words_in_both_languages():
    for tool, entry in LABELS.items():
        assert len(entry) == 3 and all(entry), tool
        for text in entry:
            assert "_" not in text and not text.endswith(("…", ".")), (tool, text)


def test_the_chat_and_the_island_read_the_same_table():
    chat = (ROOT / "frontend" / "lib" / "toolNames.ts").read_text(encoding="utf-8")
    island = (ROOT / "electron" / "lib" / "island.js").read_text(encoding="utf-8")
    assert 'from "../../electron/lib/tool-labels.json"' in chat
    assert "require('./tool-labels.json')" in island


def test_the_recent_activity_list_names_actions_too():
    inspector = (ROOT / "frontend" / "components" / "Inspector.tsx").read_text(encoding="utf-8")
    assert "event.payload?.tool ? toolName(" in inspector


def test_a_slow_action_still_says_why_it_takes_long():
    names = (ROOT / "frontend" / "lib" / "toolNames.ts").read_text(encoding="utf-8")
    assert "várias pesquisas e sítios" in names
