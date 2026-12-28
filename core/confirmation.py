"""What the approval dialog says, and why it says that much.

"O Nano pretende executar 'pc.window.close' sobre 'window:786686'. Confirmas?"
is not consent. It names a capability the person has never heard of and a
handle that means nothing to them, and the only thing they can really do with
it is press Yes.

So a confirmation is built from three things they can actually judge:

    ACTION   FECHAR JANELA
    TARGET   Discord — #chat-dos-adm
    SCOPE    Esta janela

and, where knowing the size of the decision changes the decision, a PREVIEW:
how many windows a batch close will affect and what they are called, or how
many files are inside the folder being recycled. "Fecha tudo do Discord" is a
different request at one window than at nine, and the person approving it is
entitled to know which one they are agreeing to before they agree.

A key or a shortcut says which one it is and which window it goes to, by
program and title. Pasting says that it pastes whatever is on the clipboard,
and the card is built without looking at it.

Everything here is READ-ONLY and best-effort. It runs before the action is
authorised, so it must never change anything, and a preview that cannot be
produced simply is not shown -- a failure to describe the target must never
become a failure to ask.
"""
from __future__ import annotations

import logging
import unicodedata

from core.i18n import tr

logger = logging.getLogger("nano.confirmation")

#: Set on the arguments by PermissionManager, never by the model, when the
#: question is asked because the conversation holds something from outside.
AFTER_OUTSIDE_CONTENT = "_after_outside_content"

#: capability -> the headline a person reads first. Deliberately verbs in
#: capitals: the eye lands on WHAT WILL HAPPEN before anything else.
ACTION_LABELS: dict[str, str] = {
    "pc.window.close": "FECHAR JANELA",
    "pc.window.batch_close": "FECHAR TODAS AS JANELAS",
    "pc.screen.capture": "CAPTURAR O ECRÃ",
    "pc.screen.read_text": "LER O TEXTO DO ECRÃ",
    "pc.screen.describe": "VER O ECRÃ COM IA",
    "pc.screen.watch": "VIGIAR O ECRÃ",
    "pc.clipboard.read": "LER A ÁREA DE TRANSFERÊNCIA",
    "pc.clipboard.write": "COPIAR PARA A ÁREA DE TRANSFERÊNCIA",
    "pc.clipboard.clear": "LIMPAR A ÁREA DE TRANSFERÊNCIA",
    "pc.input.type": "ESCREVER NUMA APLICAÇÃO",
    "pc.input.paste": "COLAR (CTRL+V)",
    "pc.input.cut": "CORTAR (CTRL+X)",
    "pc.input.key": "CARREGAR NUMA TECLA",
    "pc.input.key_destructive": "CARREGAR NUMA TECLA QUE APAGA",
    "pc.input.hotkey": "USAR UM ATALHO DE TECLADO",
    "pc.folder.create": "CRIAR PASTA",
    "pc.file.create": "CRIAR FICHEIRO",
    "pc.file.copy": "COPIAR FICHEIRO",
    "pc.file.move": "MOVER FICHEIRO",
    "pc.file.rename": "MUDAR O NOME",
    "pc.file.recycle": "MOVER PARA A RECICLAGEM",
    "pc.folder.recycle": "MOVER PASTA PARA A RECICLAGEM",
    "pc.session.lock": "BLOQUEAR A SESSÃO",
    "pc.power.sleep": "SUSPENDER O COMPUTADOR",
    "pc.power.restart": "REINICIAR O COMPUTADOR",
    "pc.power.shutdown": "DESLIGAR O COMPUTADOR",
    "pc.session.logoff": "TERMINAR A SESSÃO DO WINDOWS",
    "filesystem.write": "ESCREVER FICHEIRO",
    "filesystem.delete": "APAGAR FICHEIRO",
    # "shell.execute": "EXECUTAR COMANDO" was here. A capability that can never
    # be confirmed must not own an approval headline -- the label is what a
    # card would have said, and there is no card. See core/capabilities.py.
    "browser.submit": "SUBMETER FORMULÁRIO",
    "external.send": "ENVIAR PARA FORA DO COMPUTADOR",
    "process.start": "INICIAR PROCESSO",
    "process.kill": "TERMINAR PROCESSO",
    "credential.write": "ALTERAR CREDENCIAIS",
    "financial.transaction": "TRANSAÇÃO FINANCEIRA",
}

#: The scope line: what the approval reaches, in the person's terms.
SCOPE_LABELS: dict[str, str] = {
    "pc.window.close": "Apenas esta janela",
    "pc.window.batch_close": "Todas as janelas desta aplicação",
    "pc.screen.capture": "Tudo o que estiver visível no ecrã",
    "pc.screen.read_text": "O texto visível é lido localmente e enviado ao modelo (dados sensíveis ocultos)",
    "pc.screen.describe": "Uma imagem do que está visível vai ao modelo de visão (na nuvem, salvo no modo LOCAL) e não é guardada",
    "pc.screen.watch": "Títulos das janelas e, se ligado, o texto do ecrã lido localmente, durante o tempo pedido; nada é guardado nem enviado",
    "pc.clipboard.read": "O que copiaste por último",
    "pc.clipboard.write": "Substitui o que tens copiado",
    "pc.clipboard.clear": "Apaga o que tens copiado",
    "pc.input.type": "Escreve como se fosses tu, nesta janela",
    "pc.input.paste": "Cola o que está na área de transferência, seja o que for; este cartão não o mostra",
    "pc.input.cut": "Tira o que estiver selecionado e substitui o que tens copiado",
    "pc.input.key": "Só desta vez",
    "pc.input.key_destructive": "Nesta janela",
    "pc.input.hotkey": "Só desta vez",
    "pc.folder.create": "Este caminho",
    "pc.file.create": "Este caminho",
    "pc.file.copy": "Origem e destino",
    "pc.file.move": "Origem e destino",
    "pc.file.rename": "Este ficheiro",
    "pc.file.recycle": "Vai para a Reciclagem; podes recuperar",
    "pc.folder.recycle": "Vai para a Reciclagem, com todo o conteúdo",
    "pc.session.lock": "Sessão do Windows",
    "pc.power.sleep": "Todo o computador",
    "pc.power.restart": "Todo o computador, e tudo o que estiver aberto",
    "pc.power.shutdown": "Todo o computador, e tudo o que estiver aberto",
    "pc.session.logoff": "Sessão do Windows, e tudo o que estiver aberto",
}

#: What a key and a shortcut are called on the card, by the name they have in
#: core/pc_control/keyboard.py. Paste and cut are capabilities of their own.
KEY_LABELS: dict[str, str] = {
    "enter": "ENTER", "escape": "ESC", "tab": "TAB", "space": "ESPAÇO",
    "backspace": "BACKSPACE", "delete": "DELETE",
    "up": "SETA PARA CIMA", "down": "SETA PARA BAIXO",
    "left": "SETA PARA A ESQUERDA", "right": "SETA PARA A DIREITA",
    "home": "HOME", "end": "END", "page_up": "PAGE UP", "page_down": "PAGE DOWN",
}
HOTKEY_LABELS: dict[str, str] = {
    "copy": "COPIAR (CTRL+C)", "select_all": "SELECIONAR TUDO (CTRL+A)",
    "undo": "ANULAR (CTRL+Z)", "redo": "REFAZER (CTRL+Y)",
    "save": "GUARDAR (CTRL+S)", "find": "PROCURAR (CTRL+F)",
    "address_bar": "IR PARA A BARRA DE ENDEREÇO (CTRL+L)",
    "switch_window": "MUDAR DE JANELA (ALT+TAB)",
    "show_desktop": "MOSTRAR O AMBIENTE DE TRABALHO (WIN+D)",
}

#: The capabilities whose card names a key and the window it goes to.
KEY_CAPABILITIES = frozenset({
    "pc.input.key", "pc.input.key_destructive", "pc.input.hotkey", "pc.input.paste", "pc.input.cut",
})

#: The most of a window title the card shows.
MAX_TITLE_CHARS = 120


def _window_phrase(value: str) -> str:
    """"window:12345" or "window:Bloco" -> something a person recognises."""
    if value == "desktop":
        return tr("Ambiente de trabalho")      # a shortcut that acts on no window
    rest = value[len("window:"):] if value.startswith("window:") else value
    rest = rest.strip()
    if not rest or rest == "*":
        return tr("Janela em primeiro plano")
    return rest if not rest.isdigit() else tr("Janela #{rest}", rest=rest)


#: Target prefixes, in the order they are tried, mapped to a human phrasing.
_TARGET_PREFIXES = (
    ("recycle:", lambda rest: rest),
    ("create:", lambda rest: rest),
    ("file:", lambda rest: rest.replace(" -> ", "  →  ")),
    ("folder:", lambda rest: tr("Pasta {rest}", rest=rest)),
    ("windows:", lambda rest: tr("Aplicação {name}", name=rest.split(':', 1)[0])),
    ("window:", _window_phrase),
    ("app:", lambda rest: rest),
    ("apps:", lambda _rest: tr("Aplicações abertas")),
    ("clipboard:", lambda _rest: tr("Área de transferência")),
    ("input:type:", lambda rest: _window_phrase(rest.split(":#", 1)[0])),
    ("input:key:", lambda rest: _window_phrase(rest.split(":", 1)[-1])),
    ("input:hotkey:", lambda rest: _window_phrase(rest.split(":", 1)[-1])),
    ("pointer:scroll:", lambda rest: _window_phrase(rest)),
    ("screen:", lambda rest: tr("Ecrã completo") if rest == "desktop" else _window_phrase(rest)),
    ("settings:", lambda rest: tr("Definições: {rest}", rest=rest)),
    ("search:", lambda rest: rest.split(":", 1)[-1]),
    ("power:", lambda _rest: tr("Sessão do Windows")),
    ("session:", lambda _rest: tr("Sessão do Windows")),
    ("system:", lambda rest: tr("Estado do sistema ({rest})", rest=rest)),
    ("display:", lambda rest: tr("Monitor {rest}", rest=rest)),
    ("volume:", lambda _rest: tr("Volume do sistema")),
    ("media:", lambda rest: tr("Reprodução ({rest})", rest=rest)),
    ("query:", lambda rest: f"“{rest}”"),
)


def humanise_target(target) -> str:
    """A permission target, rendered for a person rather than for a log line."""
    text = str(target or "").strip()
    if not text:
        return "—"
    for prefix, render in _TARGET_PREFIXES:
        if text.startswith(prefix):
            try:
                return render(text[len(prefix):]) or text
            except Exception:
                return text
    return text


def _plain(text) -> str:
    """Words NANO did not write, as the card may show them: one line, nothing
    invisible, no mark that turns the direction of the text around, no quote
    that could close the card's own, and "…" where they were cut."""
    shown = []
    for char in str(text or ""):
        kind = unicodedata.category(char)
        if char.isspace() or kind == "Cc":
            shown.append(" ")
        elif not kind.startswith("C"):
            shown.append(char)
    line = " ".join("".join(shown).split()).replace("“", "'").replace("”", "'")
    return line if len(line) <= MAX_TITLE_CHARS else line[:MAX_TITLE_CHARS - 1] + "…"


def _aimed_window(args: dict) -> str | None:
    """The window a key goes to, as "program · “title”". None when it cannot be
    found, and then the card shows what the call asked for.

    It is looked up the way the tool will: the id wins over the words, and a
    loose match is no match. The program comes first because a window writes
    its own title but not the name of its program.
    """
    window_id, query = args.get("window_id"), str(args.get("query") or "").strip()
    if window_id in (None, "") and not query:
        unaimed = str(args.get("_pc_target") or "").endswith(":window:*")
        return tr("Nenhuma janela indicada") if unaimed else None
    try:
        from core.pc_control import windows

        window = windows.resolve_window(window_id=None if window_id in (None, "") else window_id,
                                        query=query or None, allow_partial=False)
        program, title = _plain(window.get("process")), _plain(window.get("title"))
    except Exception:
        logger.debug("could not name the window a key is for", exc_info=True)
        return None
    return " · ".join(part for part in (program, f"“{title}”" if title else "") if part) or None


def _key_action(capability: str, args: dict) -> str | None:
    """The headline with the key or shortcut in it, None when it is not known.

    Read from the target the yes is bound to ("input:key:enter:window:12"),
    which the model cannot write.
    """
    parts = str(args.get("_pc_target") or "").split(":", 3)
    pressed = parts[2] if len(parts) == 4 and parts[0] == "input" else ""
    if capability == "pc.input.hotkey" and pressed in HOTKEY_LABELS:
        return tr(HOTKEY_LABELS[pressed])
    if capability in ("pc.input.key", "pc.input.key_destructive") and pressed in KEY_LABELS:
        return f"{tr(ACTION_LABELS[capability])}: {tr(KEY_LABELS[pressed])}"
    return None


def _preview(capability: str, args: dict) -> dict:
    """Extra facts that change the size of the decision. Read-only, best-effort.

    Only three cases need it, and all are cases where the same sentence can
    mean a small thing or a large one:

    * a batch close, where "todas as janelas do Discord" is one window or nine;
    * recycling a folder, where the name says nothing about what is inside;
    * looking at the screen with AI, where who receives the picture depends on
      the provider mode. It is read from the settings, never from the network.

    Any failure here is swallowed. Not being able to DESCRIBE a target must
    never turn into not ASKING about it.
    """
    try:
        if capability == "pc.window.batch_close":
            from core.pc_control import windows

            group = windows.resolve_group(str(args.get("app") or ""))
            return {"count": len(group),
                    "items": [w["title"] for w in group[:10]],
                    "note": tr("{count} janela(s) serão fechadas.", count=len(group))}

        if capability == "pc.screen.describe":
            from core import vision

            note = vision.destination_note()
            return {"note": note} if note else {}

        if capability in {"pc.file.recycle", "pc.folder.recycle"}:
            from core.pc_control import fileops

            item = fileops.preview_recycle(str(args.get("path") or ""))
            preview = {"items": [item.get("path") or ""]}
            contains = item.get("contains")
            if contains is not None:
                preview["count"] = contains
                preview["note"] = tr("A pasta contém {count} item(ns).", count=contains)
            elif item.get("size_bytes") is not None:
                preview["note"] = f"{item['size_bytes']} bytes."
            return preview
    except Exception:
        logger.debug("could not preview %s", capability, exc_info=True)
    return {}


def describe(capability: str, args: dict | None = None, *,
             risk: str | None = None, target: str | None = None) -> dict:
    """The structured content of one approval card.

    Returns action / target / scope / risk plus an optional preview. The caller
    renders it; nothing here decides anything.
    """
    args = dict(args or {})
    # What the call really acts on comes first, the same order the grant binds
    # to (PermissionManager._resolve_target). A free-form ``target`` the model
    # wrote is only a label: shown first, it let a card read "old-installer.tmp"
    # while ``path`` deleted the Taxes folder.
    resolved_target = target or args.get("_pc_target") or args.get("path") \
        or args.get("url") or args.get("command") or args.get("target")
    action = tr(ACTION_LABELS[capability]) if capability in ACTION_LABELS else _fallback_action(capability)
    where = humanise_target(resolved_target)
    if capability in KEY_CAPABILITIES:
        action, where = _key_action(capability, args) or action, _aimed_window(args) or _plain(where)
    scope = tr(SCOPE_LABELS.get(capability, "Esta execução"))
    if args.get(AFTER_OUTSIDE_CONTENT):
        scope += ". " + tr("Esta conversa tem conteúdo de fora (uma página, um ficheiro ou um documento). "
                           "Autoriza só se foste tu que pediste.")

    return {
        "capability": capability,
        "action": action,
        "target": where,
        "raw_target": str(resolved_target) if resolved_target else None,
        "scope": scope,
        "risk": str(risk or "").upper() or None,
        "preview": _preview(capability, args),
    }


def _fallback_action(capability: str) -> str:
    """A readable headline for a capability with no entry in the table.

    Never "Permitir ação?": an unlisted capability still gets a sentence naming
    what it is, so a new tool that nobody labelled is verbose rather than
    opaque.
    """
    parts = [part for part in str(capability or "").replace("_", ".").split(".") if part]
    if not parts:
        return tr("AÇÃO DESCONHECIDA")
    return " ".join(parts[1:] or parts).upper()


def message(capability: str, args: dict | None = None) -> str:
    """One line for clients that can only show a string."""
    described = describe(capability, args)
    return f"{described['action']} — {described['target']}"


__all__ = ["ACTION_LABELS", "SCOPE_LABELS", "describe", "humanise_target", "message"]
