"""
Nano Plugin: Smart Life
IoT via REST webhooks + RAG over local documents (PDFs).
"""

import logging
from pathlib import Path
from typing import Any

import httpx

from core import attachments
from core.i18n import tr
from core.memory import get_memory
from core.safe_http import public_async_client

logger = logging.getLogger("nano.plugins.smart_life")


# ─── IoT / Smart Home ─────────────────────────────────────────────────────────

async def send_iot_command(device: str, action: str,
                            value: Any = None, webhook_url: str | None = None) -> dict:
    """Envia comando REST para dispositivo IoT (luzes, tomadas, etc.)."""
    if not webhook_url:
        return {
            "error": "webhook_url não configurado. Adiciona o URL do teu hub IoT em settings.yaml",
            "hint":  "Compatível com Home Assistant, n8n, Make, Zapier ou qualquer REST API."
        }

    payload = {"device": device, "action": action}
    if value is not None:
        payload["value"] = value

    try:
        async with public_async_client(timeout=10) as client:
            resp = await client.post(webhook_url, json=payload)
            resp.raise_for_status()
            return {
                "success":    True,
                "device":     device,
                "action":     action,
                "status_code": resp.status_code,
                "response":   resp.text[:500],
            }
    except httpx.ConnectError:
        return {"error": f"Não consigo alcançar o hub IoT em {webhook_url}"}
    except httpx.HTTPStatusError as exc:
        return {"error": f"IoT respondeu com erro {exc.response.status_code}"}
    except Exception as exc:
        return {"error": f"Falha IoT: {exc}"}


async def phone_notification(message: str, webhook_url: str | None = None) -> dict:
    """Envia notificação para o telemóvel via webhook (Pushover, ntfy, etc.)."""
    if not webhook_url:
        return {"error": "webhook_url não configurado para notificações mobile."}
    try:
        async with public_async_client(timeout=10) as client:
            resp = await client.post(webhook_url, json={"message": message, "title": "Nano"})
            return {"success": resp.status_code < 400, "message": message}
    except Exception as exc:
        return {"error": f"Falha ao enviar notificação: {exc}"}


# ─── RAG sobre PDFs locais ────────────────────────────────────────────────────

#: The most text indexed from one document. A full 60-page text has about half
#: of this; more than it is a file built to be heavy.
MAX_INDEX_CHARS = 400_000


def index_pdf(file_path: str) -> dict:
    """Indexa um PDF para pesquisa local (RAG).

    Os limites de tamanho e de páginas são os dos PDFs anexados ao chat
    (core/attachments.py): um ficheiro preparado para gastar a memória do PC é
    recusado aqui tal como lá.
    """
    path = Path(file_path)
    if not path.is_file():
        return {"error": tr("Ficheiro não encontrado: {name}", name=file_path)}
    size_mb = attachments.MAX_PDF_BYTES // (1024 * 1024)
    too_big = tr("Este PDF é demasiado grande para indexar: o máximo é {size} MB.", size=size_mb)
    try:
        # O tamanho é visto antes de ler, e a leitura para no limite mesmo que
        # o ficheiro cresça entretanto.
        if path.stat().st_size > attachments.MAX_PDF_BYTES:
            return {"error": too_big}
        with path.open("rb") as handle:
            raw = handle.read(attachments.MAX_PDF_BYTES + 1)
        read = attachments.read_pdf(raw, max_chars=MAX_INDEX_CHARS)
        if read.problem:
            return {"error": {
                "too_big": too_big,
                "no_reader": tr("Falta o leitor de PDF neste PC."),
                "encrypted": tr("“{name}” está protegido por palavra-passe e não pode ser lido.", name=path.name),
                "damaged": tr("Não consegui ler “{name}”: o ficheiro parece estar danificado.", name=path.name),
                "no_text": tr("“{name}” não tem texto selecionável; pode ser uma digitalização.", name=path.name),
            }[read.problem]}

        text = "\n".join(page for _number, page in read.pages)[:MAX_INDEX_CHARS]
        success = get_memory().index_document(
            doc_id=path.stem,
            text=text,
            metadata={"filename": path.name, "path": str(path)},
        )
        if not success:
            return {"error": tr("Não consegui guardar “{name}” na memória.", name=path.name)}
        message = tr("“{name}” indexado! Agora posso responder a perguntas sobre ele.", name=path.name)
        if read.truncated:
            message += " " + tr("É um documento grande: só li as primeiras {read} de {total} páginas.",
                                read=read.pages_read, total=read.total_pages)
        return {
            "success": True,
            "file": path.name,
            "chars": len(text),
            "pages": read.pages_read,
            "total_pages": read.total_pages,
            "truncated": read.truncated,
            "message": message,
        }
    except Exception as exc:
        logger.warning("Falha ao indexar um PDF: %s", type(exc).__name__)
        return {"error": tr("Não consegui ler “{name}”: o ficheiro parece estar danificado.", name=path.name)}


def search_documents(query: str, n_results: int = 5) -> dict:
    """Pesquisa nos documentos indexados (RAG local, SQLite FTS5)."""
    try:
        results = get_memory().search_documents(query, n_results)
        if not results:
            return {"message": "Não encontrei documentos relevantes. Já indexaste algum PDF?",
                    "results": []}
        return {"query": query, "results": results, "count": len(results)}
    except Exception as exc:
        return {"error": f"Falha na pesquisa RAG: {exc}"}


def list_indexed_documents() -> dict:
    """Lista todos os documentos indexados no RAG."""
    try:
        docs = get_memory().list_documents()
    except Exception as exc:
        return {"error": str(exc)}
    return {"docs": docs, "count": len(docs)}


def get_tools() -> list[dict]:
    return [
        {"type": "function", "function": {
            "name": "iot_command",
            "description": "Envia comando para dispositivo IoT (luzes, tomadas, etc.) via webhook REST.",
            "parameters": {"type": "object", "required": ["device","action"], "properties": {
                "device":      {"type": "string", "description": "Nome do dispositivo (ex: 'luz_sala')"},
                "action":      {"type": "string", "description": "Acção (ex: 'on', 'off', 'dim')"},
                "value":       {"type": "number",  "description": "Valor opcional (ex: brilho 50)"},
                "webhook_url": {"type": "string",  "description": "URL do hub IoT"},
            }},
        }},
        {"type": "function", "function": {
            "name": "phone_notify",
            "description": "Envia notificação push para o telemóvel do utilizador.",
            "parameters": {"type": "object", "required": ["message"], "properties": {
                "message":     {"type": "string"},
                "webhook_url": {"type": "string"},
            }},
        }},
        {"type": "function", "function": {
            "name": "rag_index_pdf",
            "description": "Indexa um PDF local para que o Nano possa responder perguntas sobre ele.",
            "parameters": {"type": "object", "required": ["file_path"], "properties": {
                "file_path": {"type": "string", "description": "Caminho completo para o PDF"},
            }},
        }},
        {"type": "function", "function": {
            "name": "rag_search",
            "description": "Pesquisa semanticamente nos documentos indexados. Usa quando o utilizador pergunta sobre os seus PDFs ou documentos.",
            "parameters": {"type": "object", "required": ["query"], "properties": {
                "query":     {"type": "string"},
                "n_results": {"type": "integer", "default": 5},
            }},
        }},
        {"type": "function", "function": {
            "name": "rag_list_docs",
            "description": "Lista todos os documentos indexados disponíveis para RAG.",
            "parameters": {"type": "object", "properties": {}},
        }},
    ]


TOOL_HANDLERS: dict = {
    "iot_command":   lambda a: send_iot_command(**a),
    "phone_notify":  lambda a: phone_notification(**a),
    "rag_index_pdf": lambda a: index_pdf(**a),
    "rag_search":    lambda a: search_documents(**a),
    "rag_list_docs": lambda _: list_indexed_documents(),
}
