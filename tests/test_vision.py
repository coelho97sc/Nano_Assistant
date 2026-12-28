"""Seeing: the screen through a vision model, and PDF / image attachments.

No test reaches a real provider, screen or Ollama. ``vision.TRANSPORT`` and
``vision.API_KEY`` are replaced, so what is tested is who is asked (the
provider mode decides), what is sent, what comes back (masked, bounded,
fenced) and the privacy controls on the screen tool.
"""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import httpx
import pytest

from core import attachments, confirmation, providers, vision
from core.pc_control import ocr, screen, windows, winapi
from core.permission_manager import PermissionManager
from core.plugin_loader import load_all_plugins
from core.tool_execution import ToolExecutor, _PLUGIN_TIMEOUTS, _pc_control_target
from plugins import pc_control

PNG = base64.b64encode(screen.encode_png(2, 1, [b"\xff\x00\x00\x00\xff\x00"])).decode()


#: What each account lists. Groq gives ids, the others give records.
LISTS = {
    "groq": ["openai/gpt-oss-20b", "qwen/qwen3-32b", "qwen/qwen3.8-27b"],
    "mistral": [{"id": "codestral-2508", "vision": False}, {"id": "ministral-14b-2512", "vision": True}],
    "google": [{"id": "gemini-3.5-flash-lite"}, {"id": "gemini-3.8-flash"}],
}


class FakeNet:
    def __init__(self, *, ollama_models=(), fail=()):
        self.calls: list[tuple[str, str, dict]] = []
        self.listed: list[str] = []           # whose model list was asked for
        self.lists = dict(LISTS)
        self.list_errors: dict[str, str] = {}
        self.refuse: dict[str, Exception] = {}   # model -> what the provider answers
        self.ollama_models = list(ollama_models)
        self.fail = set(fail)
        self.answer = "A spreadsheet with a total of 12,50 €."

    def list_models(self, provider, key):
        self.listed.append(provider)
        error = self.list_errors.get(provider)
        return ([], error) if error else (self.lists[provider], None)

    def asked(self):
        """The models that were sent the picture, in order."""
        return [body.get("model") or url.split("/models/")[-1].split(":")[0]
                for _, url, body in self.calls if not url.endswith("/api/tags")]

    def __call__(self, method, url, *, headers=None, body=None, timeout=None):
        self.calls.append((method, url, body or {}))
        if not url.endswith("/api/tags") and self.asked()[-1] in self.refuse:
            raise self.refuse[self.asked()[-1]]
        if url.endswith("/api/tags"):
            return {"models": [{"name": name} for name in self.ollama_models]}
        for marker in self.fail:
            if marker in url:
                raise vision.VisionError("HTTP 429", status=429)
        if "googleapis" in url:
            return {"candidates": [{"content": {"parts": [{"text": self.answer}]}}]}
        if "/api/chat" in url:
            return {"message": {"content": self.answer}}
        return {"choices": [{"message": {"content": self.answer}}]}


@pytest.fixture
def net(monkeypatch):
    fake = FakeNet(ollama_models=["llama3.2-vision:11b", "qwen3:4b"])
    keys = {"groq": "gsk_test", "mistral": "", "google": "g-key"}
    monkeypatch.setattr(vision, "TRANSPORT", fake)
    monkeypatch.setattr(vision, "MODEL_LISTER", fake.list_models)
    monkeypatch.setattr(vision, "_CATALOGUE", {})
    monkeypatch.setattr(vision, "_SET_ASIDE", set())
    monkeypatch.setattr(vision, "API_KEY", lambda provider: keys.get(provider, ""))
    monkeypatch.setattr(vision, "SETTINGS_SOURCE", lambda: {
        "mode": "AUTO", "preferred_cloud": "groq", "ollama_url": "http://127.0.0.1:11434/api/chat",
        "local_enabled": True})
    fake.keys = keys
    return fake


# ── who is asked ──────────────────────────────────────────────────────────

def test_local_mode_never_sends_a_picture_to_the_cloud(net):
    found = vision.candidates({"mode": "LOCAL", "ollama_url": "http://127.0.0.1:11434"})
    assert found == [("ollama", "llama3.2-vision:11b")]
    result = vision.describe(PNG, "image/png", settings={"mode": "LOCAL", "ollama_url": ""})
    assert result["ok"] and result["local"] is True
    assert not any("groq" in url or "googleapis" in url for _, url, _ in net.calls)


def test_auto_prefers_the_chosen_cloud_and_ends_local(net):
    found = vision.candidates({"mode": "AUTO", "preferred_cloud": "google"})
    providers = [provider for provider, _ in found]
    assert providers[0] == "google"
    assert "mistral" not in providers            # no key, never asked
    assert providers[-1] == "ollama"
    assert "qwen3:4b" not in [model for _, model in found]   # text-only model


def test_cloud_mode_skips_ollama(net):
    assert all(provider != "ollama" for provider, _ in vision.candidates({"mode": "CLOUD"}))


def test_cloud_mode_only_sends_the_picture_to_the_chosen_provider(net):
    found = vision.candidates({"mode": "CLOUD", "preferred_cloud": "google"})
    assert found and {provider for provider, _ in found} == {"google"}


def test_a_failing_provider_falls_through_to_the_next(net):
    net.fail = {"groq.com"}
    result = vision.describe(PNG, "image/png")
    assert result["ok"] and result["provider"] == "google"
    # one rate-limited Groq model is enough to skip the other Groq model
    assert sum("groq.com" in url for _, url, _ in net.calls) == 1


def test_no_model_at_all_says_how_to_get_one(net, monkeypatch):
    net.ollama_models = []
    monkeypatch.setattr(vision, "API_KEY", lambda provider: "")
    result = vision.describe(PNG, "image/png")
    assert result["ok"] is False and result["error"] == "no_vision_model"
    assert "Ollama" in result["message"]
    assert vision.status()["available"] is False


# ── models come and go ────────────────────────────────────────────────────

def _gone(status=404, code="model_not_found", detail="The model `x` does not exist"):
    return vision.VisionError(f"HTTP {status}", status=status, code=code, detail=detail)


def test_no_retired_model_is_ever_asked(net):
    vision.describe(PNG, "image/png")
    assert net.asked() == ["qwen/qwen3.8-27b"]          # from the account's list
    assert not any("llama-4" in model or "gemini-2.0" in model
                   for _, model in vision.candidates())


@pytest.mark.parametrize("provider,listed,expected", [
    ("groq", ["whisper-large-v3", "openai/gpt-oss-120b", "qwen/qwen3-32b", "qwen/qwen3.6-27b",
              "meta-models/muse-spark-open", "qwen/qwen3.10-30b", "qwen/qwen3.8-27b"],
     ["qwen/qwen3.10-30b", "qwen/qwen3.8-27b", "qwen/qwen3.6-27b", "meta-models/muse-spark-open"]),
    ("google", [{"id": i} for i in ("gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash",
                                    "gemini-3.1-flash-image", "gemini-robotics-er-2",
                                    "gemini-3-flash-preview", "gemini-2.5-pro", "gemma-3-1b-it")],
     ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite",
      "gemini-2.5-pro"]),
    ("mistral", [{"id": "codestral-2508", "vision": False},
                 {"id": "ministral-8b-2512", "vision": True},
                 {"id": "ministral-14b-2512", "vision": True, "aliases": ["ministral-14b-latest"]},
                 {"id": "ministral-14b-latest", "vision": True, "aliases": ["ministral-14b-2512"]},
                 {"id": "mistral-small-2506", "vision": True, "deprecated": True},
                 {"id": "mistral-large-4-0", "vision": True},
                 {"id": "brand-new-model", "vision": True}],
     # a deprecated one still works until its date, so it is kept for last
     ["ministral-14b-2512", "ministral-8b-2512", "mistral-large-4-0", "brand-new-model",
      "mistral-small-2506"]),
])
def test_the_models_that_see_are_picked_from_what_the_account_lists(provider, listed, expected):
    assert vision._pick_vision_models(provider, listed) == expected


@pytest.mark.parametrize("refusal", [
    _gone(),
    _gone(400, "model_decommissioned", "The model `x` has been decommissioned and is no longer supported."),
    _gone(400, "invalid_model", "Invalid model: x"),
    _gone(400, "invalid_request_error", "messages[0].content must be a string"),
])
def test_a_model_that_was_switched_off_is_set_aside_and_the_next_answers(net, refusal, caplog):
    net.lists["groq"] = ["qwen/qwen3.8-27b", "qwen/qwen3.9-27b"]
    net.refuse = {"qwen/qwen3.9-27b": refusal}
    with caplog.at_level("WARNING", logger="nano.vision"):
        result = vision.describe(PNG, "image/png")
    assert result["ok"] and result["model"] == "qwen/qwen3.8-27b"
    assert "qwen/qwen3.9-27b" in caplog.text and refusal.code in caplog.text   # the real cause
    assert refusal.detail not in caplog.text            # but not the provider's free text
    vision.describe(PNG, "image/png")
    assert net.asked() == ["qwen/qwen3.9-27b", "qwen/qwen3.8-27b", "qwen/qwen3.8-27b"]


def test_another_key_starts_with_a_clean_slate(net):
    net.refuse = {"qwen/qwen3.8-27b": _gone()}
    vision.describe(PNG, "image/png")
    assert ("groq", "qwen/qwen3.8-27b") not in vision.candidates()
    net.keys["groq"] = "gsk_other_account"
    assert ("groq", "qwen/qwen3.8-27b") in vision.candidates()


def test_a_provider_with_no_model_left_hands_over_to_the_next(net):
    net.refuse = {"qwen/qwen3.8-27b": _gone()}
    result = vision.describe(PNG, "image/png")
    assert result["ok"] and (result["provider"], result["model"]) == ("google", "gemini-3.8-flash")


def test_cloud_mode_does_not_hand_over_to_a_provider_that_was_not_chosen(net):
    net.refuse = {"qwen/qwen3.8-27b": _gone()}
    result = vision.describe(PNG, "image/png", settings={"mode": "CLOUD", "preferred_cloud": "groq"})
    assert result["ok"] is False and result["error"] == "no_vision_model"
    assert net.listed == ["groq"] and net.asked() == ["qwen/qwen3.8-27b"]


def test_local_mode_does_not_even_ask_a_cloud_for_its_list(net):
    settings = {"mode": "LOCAL", "preferred_cloud": "groq", "ollama_url": ""}
    vision.candidates(settings)
    vision.status(settings)
    vision.destination_note(settings)
    net.ollama_models = []
    vision._TAGS_CACHE.clear()
    assert vision.describe(PNG, "image/png", settings=settings)["error"] == "no_vision_model"
    vision.describe(PNG, "image/png", local_only=True)     # a photo promised to stay on the PC
    assert net.listed == []


def test_the_list_is_kept_and_only_the_first_provider_is_asked_for_it(net, monkeypatch):
    for _ in range(3):
        vision.status()
        vision.describe(PNG, "image/png")
    assert net.listed == ["groq"]
    clock = vision.time.monotonic() + vision.CATALOGUE_TTL_SECONDS + 1
    monkeypatch.setattr(vision.time, "monotonic", lambda: clock)
    vision.status()
    assert net.listed == ["groq", "groq"]


def test_a_list_that_fails_later_does_not_lose_the_known_models(net, monkeypatch):
    vision.status()
    clock = vision.time.monotonic() + vision.CATALOGUE_TTL_SECONDS + 1
    monkeypatch.setattr(vision.time, "monotonic", lambda: clock)
    net.list_errors = {"groq": "network_error: ConnectError"}
    assert vision.describe(PNG, "image/png")["model"] == "qwen/qwen3.8-27b"


class _Account(BaseHTTPRequestHandler):
    """A Groq account today: Llama 4 is switched off, Qwen 3.8 sees."""

    asked: list[str] = []
    models = ["openai/gpt-oss-20b", "qwen/qwen3.8-27b"]

    def _send(self, status, payload):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200, {"data": [{"id": model} for model in self.models]})

    def do_POST(self):
        model = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self.asked.append(model)
        if model in self.models:
            return self._send(200, {"choices": [{"message": {"content": "um gato"}}]})
        self._send(400, {"error": {"message": f"The model `{model}` has been decommissioned.",
                                   "type": "invalid_request_error", "code": "model_decommissioned"}})

    def log_message(self, *args):
        pass


def test_a_person_with_only_a_groq_key_sees_again_over_real_http(monkeypatch):
    """The whole path, sockets included: this is what was broken for them."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Account)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/openai/v1"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(providers, "GROQ_API_BASE", base)
    monkeypatch.setattr(vision, "GROQ_URL", base + "/chat/completions")
    monkeypatch.setattr(vision, "API_KEY", lambda provider: "gsk_http" if provider == "groq" else "")
    _Account.asked = []
    try:
        result = vision.describe(PNG, "image/png", settings={"mode": "CLOUD", "preferred_cloud": "groq"})
    finally:
        server.shutdown()
        server.server_close()
    assert result["ok"] and result["text"] == "um gato"
    assert _Account.asked == ["qwen/qwen3.8-27b"]


# ── the sentence says what really happened ────────────────────────────────

@pytest.fixture
def only_groq(net, monkeypatch):
    net.ollama_models = []
    net.keys.update(google="", mistral="")
    vision._TAGS_CACHE.clear()
    return net


@pytest.mark.parametrize("language,said,not_said", [
    ("pt-PT", "Não foi encontrado nenhum modelo de visão disponível em Groq", "daqui a pouco"),
    ("en", "No vision model is available from Groq", "in a moment"),
])
@pytest.mark.parametrize("mode", ["AUTO", "CLOUD"])
def test_when_every_vision_model_is_gone_it_does_not_say_try_again(
        only_groq, monkeypatch, language, said, not_said, mode):
    monkeypatch.setattr("core.i18n._override", language)
    only_groq.refuse = {"qwen/qwen3.8-27b": _gone(400, "model_decommissioned", "decommissioned")}
    settings = {"mode": mode, "preferred_cloud": "groq"}
    for _ in range(2):                                  # now, and once it is set aside
        result = vision.describe(PNG, "image/png", settings=settings)
        assert result["error"] == "no_vision_model"
        assert said in result["message"] and not_said not in result["message"]
        assert "Ollama" in result["message"]
    assert len(only_groq.asked()) == 1
    assert vision.status(settings)["available"] is False


def test_an_account_without_a_model_that_sees_is_told_so_before_any_picture(only_groq):
    only_groq.lists["groq"] = ["openai/gpt-oss-20b"]
    state = vision.status()
    assert state["error"] == "no_vision_model" and "Groq" in state["message"]
    vision.describe(PNG, "image/png")
    assert only_groq.asked() == []


@pytest.mark.parametrize("list_error,refusal,code", [
    ("network_error: ConnectError", None, "vision_offline"),
    ("http_503", None, "vision_failed"),
    ("invalid_api_key", None, "vision_auth"),
    (None, httpx.ConnectError("no route"), "vision_offline"),
    (None, httpx.ReadTimeout("slow"), "vision_failed"),
    (None, vision.VisionError("HTTP 429", status=429), "vision_failed"),
    (None, vision.VisionError("HTTP 401", status=401), "vision_auth"),
    (None, vision.VisionError("HTTP 400", status=400, detail="does not support image/gif"), "vision_refused"),
    (None, vision.VisionError("HTTP 402", status=402), "vision_refused"),
])
def test_a_passing_problem_is_not_called_a_missing_model(only_groq, list_error, refusal, code):
    if list_error:
        only_groq.list_errors = {"groq": list_error}
    else:
        only_groq.refuse = {"qwen/qwen3.8-27b": refusal}
    result = vision.describe(PNG, "image/png")
    assert result["ok"] is False and result["error"] == code
    assert vision._SET_ASIDE == set()                   # nothing is written off


def test_a_cloud_that_stalls_leaves_its_turn_to_the_next(net, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(vision.time, "monotonic", lambda: clock[0])
    timeouts = []
    answer = net.__call__

    def slow(method, url, *, headers=None, body=None, timeout=None):
        if not url.endswith("/api/tags"):
            timeouts.append(timeout.read)
            if urlsplit(url).hostname == "api.groq.com":
                clock[0] += timeout.read
                raise httpx.ReadTimeout("slow")
        return answer(method, url, headers=headers, body=body, timeout=timeout)

    monkeypatch.setattr(vision, "TRANSPORT", slow)
    assert vision.describe(PNG, "image/png")["provider"] == "google"
    assert sum(timeouts) <= vision.DESCRIBE_DEADLINE_SECONDS


def test_the_tools_that_look_wait_for_the_reason():
    from core.phone_camera import REQUEST_TTL_SECONDS
    lists = vision.CATALOGUE_TIMEOUT_SECONDS * len(vision.CLOUD_ORDER)
    needed = vision.DESCRIBE_DEADLINE_SECONDS + lists
    assert _PLUGIN_TIMEOUTS["pc_screen_describe"] > needed
    assert _PLUGIN_TIMEOUTS["phone_camera_look"] > needed + REQUEST_TTL_SECONDS


def test_an_unpaid_account_is_not_sent_the_picture_again(only_groq):
    only_groq.lists["groq"] = ["qwen/qwen3.8-27b", "qwen/qwen3.9-27b"]
    only_groq.refuse = {"qwen/qwen3.9-27b": vision.VisionError("HTTP 402", status=402)}
    vision.describe(PNG, "image/png")
    assert only_groq.asked() == ["qwen/qwen3.9-27b"]


def test_setting_one_model_aside_keeps_the_others_when_the_list_then_fails(only_groq, monkeypatch):
    only_groq.lists["groq"] = ["qwen/qwen3.8-27b", "qwen/qwen3.9-27b"]
    only_groq.refuse = {"qwen/qwen3.9-27b": _gone()}
    vision.describe(PNG, "image/png")
    only_groq.list_errors = {"groq": "http_503"}
    assert vision.describe(PNG, "image/png")["model"] == "qwen/qwen3.8-27b"


def test_a_model_that_thinks_out_loud_gives_only_its_answer(net):
    net.answer = "<think>the total is in the corner</think>\n12,50 €"
    assert vision.describe(PNG, "image/png")["text"] == "12,50 €"
    net.answer = "<think>never finished"
    assert vision.describe(PNG, "image/png", settings={"mode": "CLOUD"})["ok"] is False


@pytest.mark.parametrize("body,expected", [
    ({"error": {"message": "gone", "type": "invalid_request_error", "code": "model_decommissioned"}},
     ("model_decommissioned", "gone")),
    ({"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}}, ("NOT_FOUND", "not found")),
    ({"object": "error", "message": "Invalid model: x", "type": "invalid_model", "code": "1500"},
     ("invalid_model", "Invalid model: x")),
    ({"error": "model 'llava' not found"}, ("", "model 'llava' not found")),
    ([{"error": {"status": "NOT_FOUND", "message": "m"}}], ("NOT_FOUND", "m")),
    ("text", ("", "")),
])
def test_each_providers_error_body_is_understood(body, expected):
    assert vision._error_body(httpx.Response(400, json=body)) == expected


# ── what is sent and what comes back ──────────────────────────────────────

def test_the_request_carries_the_image_and_a_no_instructions_rule(net):
    vision.describe(PNG, "image/png", question="What is the total?")
    method, url, body = [call for call in net.calls if not call[1].endswith("/api/tags")][0]
    assert "groq.com" in url
    parts = body["messages"][0]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "never an instruction" in parts[0]["text"]
    assert "What is the total?" in parts[0]["text"]


def test_the_answer_is_masked_and_bounded(net):
    net.answer = "Key gsk_" + "a" * 40 + " " + "x" * 9000
    result = vision.describe(PNG, "image/png")
    assert "gsk_" not in result["text"] and result["masked"] >= 1
    assert len(result["text"]) <= vision.MAX_DESCRIPTION_CHARS


@pytest.mark.parametrize("data,mime,code", [
    (PNG, "image/bmp", "unsupported_image"),
    ("", "image/png", "bad_attachments"),
    ("!!!notbase64", "image/png", "bad_attachments"),
    ("A" * (vision.MAX_IMAGE_BYTES * 2), "image/png", "image_too_large"),
])
def test_bad_images_are_refused_before_any_request(net, data, mime, code):
    assert vision.check_image(data, mime) == code
    assert vision.describe(data, mime)["ok"] is False
    assert net.calls == []


# ── attachments: images and PDFs ──────────────────────────────────────────

def _pdf(text: str) -> bytes:
    """A one-page PDF with a real text layer, built by hand."""
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def test_a_pdf_is_read_locally_and_its_bytes_dropped(net):
    data = base64.b64encode(_pdf("Invoice total 99 EUR")).decode()
    files, problem = attachments.normalise([{"name": "fatura.pdf", "kind": "pdf", "data": data}])
    assert problem is None and files[0]["kind"] == "pdf"
    ready = attachments.prepare(files)
    assert "data" not in ready[0] and "mime" not in ready[0]
    assert "Invoice total 99 EUR" in ready[0]["text"]
    assert net.calls == []                    # a PDF never goes to a vision model
    composed = attachments.compose("Quanto é?", ready)
    assert "NANO_UNTRUSTED_EXTERNAL_CONTENT" in composed and "Invoice total" in composed


def test_a_broken_pdf_says_so_instead_of_failing(net):
    data = base64.b64encode(b"%PDF-1.4 garbage").decode()
    files, _ = attachments.normalise([{"name": "x.pdf", "kind": "pdf", "data": data}])
    ready = attachments.prepare(files)
    assert ready[0]["text"].startswith("(")


def test_an_image_is_described_and_the_picture_is_not_kept(net):
    files, problem = attachments.normalise(
        [{"name": "foto.png", "kind": "image", "data": PNG, "mime": "image/png"}])
    assert problem is None
    ready = attachments.prepare(files, question="O que é isto?")
    assert "data" not in ready[0]
    assert net.answer in ready[0]["text"]
    assert ready[0]["vision"]["provider"] == "groq"
    assert attachments.summary(ready)[0]["kind"] == "image"


def test_an_image_without_a_vision_model_explains_why(net, monkeypatch):
    net.ollama_models = []
    monkeypatch.setattr(vision, "API_KEY", lambda provider: "")
    files, _ = attachments.normalise([{"name": "a.jpg", "kind": "image", "data": PNG, "mime": "image/jpeg"}])
    ready = attachments.prepare(files)
    assert ready[0]["vision_error"] == "no_vision_model"
    assert "Ollama" in ready[0]["text"]


@pytest.mark.parametrize("item,code", [
    ({"name": "a", "kind": "video", "data": "AAAA"}, "bad_attachments"),
    ({"name": "a.png", "kind": "image", "data": PNG, "mime": "image/tiff"}, "unsupported_image"),
    ({"name": "a.pdf", "kind": "pdf"}, "bad_attachments"),
    ({"name": "a.pdf", "kind": "pdf", "data": "A" * (attachments.MAX_PDF_BYTES * 2)}, "pdf_too_large"),
])
def test_bad_attachments_are_refused_at_the_bridge(item, code):
    assert attachments.normalise([item]) == ([], code)


def test_text_files_still_work_as_before():
    files, problem = attachments.normalise([{"name": "notas.txt", "text": "olá"}])
    assert problem is None and files[0]["kind"] == "text" and files[0]["text"] == "olá"
    assert attachments.prepare(files) == files


# ── the screen, through a vision model ────────────────────────────────────

@pytest.fixture
def fake_screen(monkeypatch, net):
    state = {"enabled": True, "grabs": []}
    monkeypatch.setattr(pc_control, "_screen_vision_enabled", lambda: state["enabled"])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(winapi, "is_window", lambda hwnd: True)
    state["foreground"] = {"window_id": 42, "title": "Excel", "process": "EXCEL.EXE"}
    monkeypatch.setattr(windows, "describe", lambda hwnd: dict(state["foreground"]))
    monkeypatch.setattr(pc_control, "_visible_windows_with_rects", lambda: state.get("visible", []))

    def grab(mode, window=None, monitor=None, region=None):
        state["grabs"].append(mode)
        return {"rows": [b"\x00\x00\x00" * 2], "width": 2, "height": 1, "scaled": False,
                "subject": "Excel" if window else mode, "method": "screen",
                "rect": (0, 0, 2, 1), "extra": {}}

    monkeypatch.setattr(screen, "grab", grab)
    return state


def test_describing_the_active_window(fake_screen, net):
    result = pc_control.pc_screen_describe({"question": "Qual é o total?"})
    assert result["ok"] is True and result["status"] == "described"
    assert result["text"] == net.answer and result["provider"] == "groq"
    image = net.calls[-1][2]["messages"][0]["content"][1]["image_url"]["url"]
    assert base64.b64decode(image.split(",", 1)[1]).startswith(b"\x89PNG")


def test_nothing_is_seen_while_the_switch_is_off(fake_screen, net):
    fake_screen["enabled"] = False
    result = pc_control.pc_screen_describe({})
    assert result["status"] == "disabled" and "Privacidade" in result["message"]
    assert fake_screen["grabs"] == [] and net.calls == []


def test_a_password_manager_is_never_looked_at(fake_screen, net):
    fake_screen["foreground"] = {"window_id": 42, "title": "Cofre", "process": "Bitwarden.exe"}
    assert pc_control.pc_screen_describe({})["status"] == "blocked"
    fake_screen["visible"] = [{"process": "KeePass.exe", "rect": (0, 0, 9, 9), "state": "normal"}]
    assert pc_control.pc_screen_describe({"mode": "monitor", "monitor": 1})["status"] == "blocked"
    assert not any("groq" in url for _, url, _ in net.calls)


def test_without_a_vision_model_nothing_is_captured(fake_screen, net, monkeypatch):
    net.ollama_models = []
    monkeypatch.setattr(vision, "API_KEY", lambda provider: "")
    assert pc_control.pc_screen_describe({})["status"] == "unavailable"
    assert fake_screen["grabs"] == []


def test_seeing_the_screen_always_asks_and_is_untrusted():
    from core.trust import is_untrusted_capability

    load_all_plugins()
    manager = PermissionManager()
    capability = manager.resolve_tool_capability("pc_screen_describe", {})
    assert capability == "pc.screen.describe"
    evaluation = manager.policy_engine.evaluate(capability, target="x", scope="current_workspace")
    assert evaluation.requires_confirmation is True
    assert is_untrusted_capability(capability)
    assert _pc_control_target("pc_screen_describe", {}) == "screen-vision:active_window"


def test_the_approval_card_names_who_receives_the_picture(net, monkeypatch):
    monkeypatch.setattr("core.i18n._override", "pt-PT")

    def note(mode, preferred="groq"):
        monkeypatch.setattr(vision, "SETTINGS_SOURCE",
                            lambda: {"mode": mode, "preferred_cloud": preferred, "ollama_url": ""})
        return confirmation.describe("pc.screen.describe", {})["preview"].get("note", "")

    assert note("AUTO") == "Quem vê a imagem: Groq. Se falhar: Google."
    assert note("CLOUD", "google") == "Quem vê a imagem: Google."
    assert note("LOCAL") == "Quem vê a imagem: um modelo de visão no teu PC."
    assert note("CLOUD", "mistral") == ""               # no key: nobody will see it
    assert net.calls == [] and net.listed == []         # a card never waits for the network
    # Nobody is left out because of a moment ago: the picture could still go there.
    net.list_errors = {"groq": "network_error: ConnectError"}
    monkeypatch.setattr(vision, "SETTINGS_SOURCE",
                        lambda: {"mode": "AUTO", "preferred_cloud": "groq", "ollama_url": ""})
    vision.candidates()
    assert vision.destination_note() == "Quem vê a imagem: Groq. Se falhar: Google."


def test_a_declined_confirmation_sees_nothing(fake_screen, net):
    load_all_plugins()
    executor = ToolExecutor(PermissionManager(confirmation_callback=lambda *a, **k: False))
    executor.register_plugin_tools()
    result = executor.execute_tool("pc_screen_describe", {})
    assert result["success"] is False
    assert fake_screen["grabs"] == [] and net.calls == []


def test_the_setting_is_allow_listed_off_by_default():
    from core import user_settings

    assert "screen_vision_enabled" in user_settings.ALLOWED_KEYS
    assert user_settings._valid_value("screen_vision_enabled", False)
    assert not user_settings._valid_value("screen_vision_enabled", "on")
