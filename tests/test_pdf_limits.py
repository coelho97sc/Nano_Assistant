"""A PDF is never read without a limit, attached or indexed into memory.

Indexing opened the whole file and read every page: a PDF built to be heavy
could use up the PC's memory. It also covers what NANO needs from pypdf 7.
"""
from __future__ import annotations

import io

import pytest

from core import attachments
from plugins import smart_life

pypdf = pytest.importorskip("pypdf")


def make_pdf(pages: list[str], *, password: str | None = None) -> bytes:
    """A real PDF with a real text layer."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for text in pages:
        page = writer.add_blank_page(width=300, height=300)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        if text:
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode("latin-1"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    if password is not None:
        writer.encrypt(password, algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class Memory:
    def __init__(self, ok=True):
        self.ok, self.docs = ok, []

    def index_document(self, **doc):
        self.docs.append(doc)
        return self.ok


@pytest.fixture()
def index(tmp_path, monkeypatch):
    memory = Memory()
    monkeypatch.setattr(smart_life, "get_memory", lambda: memory)

    def run(raw: bytes, name="manual.pdf"):
        path = tmp_path / name
        path.write_bytes(raw)
        return smart_life.index_pdf(str(path))

    run.memory = memory
    return run


def test_the_installed_pypdf_has_the_fixes():
    version = tuple(int(part) for part in pypdf.__version__.split(".")[:3])
    assert version >= (7, 4, 2), "CVE-2026-150312 and the text extraction limits that followed it"


def test_a_normal_pdf_is_indexed_whole(index):
    result = index(make_pdf(["Ola mundo", "", "Segunda parte"]))
    assert result["success"] and result["pages"] == result["total_pages"] == 3
    assert result["truncated"] is False
    text = index.memory.docs[0]["text"]
    assert "Ola mundo" in text and "Segunda parte" in text


def test_only_the_first_pages_of_a_long_pdf_are_indexed_and_it_says_so(index):
    total = attachments.MAX_PDF_PAGES + 5
    result = index(make_pdf([f"pagina{n}fim" for n in range(1, total + 1)]))
    text = index.memory.docs[0]["text"]
    assert f"pagina{attachments.MAX_PDF_PAGES}fim" in text
    assert f"pagina{attachments.MAX_PDF_PAGES + 1}fim" not in text
    assert result["truncated"] and result["pages"] == attachments.MAX_PDF_PAGES
    assert str(total) in result["message"]


def test_a_pdf_over_the_size_limit_is_never_opened(index, monkeypatch):
    monkeypatch.setattr(attachments, "MAX_PDF_BYTES", 1024 * 1024)
    monkeypatch.setattr(pypdf, "PdfReader", lambda *_a, **_k: pytest.fail("the file was opened"))
    result = index(b"%PDF-1.7\n" + b"0" * (1024 * 1024))
    assert "1 MB" in result["error"] and not index.memory.docs
    assert attachments.pdf_text(b"0" * (1024 * 1024 + 1))[0].startswith("(")


def test_the_indexed_text_has_a_limit(index, monkeypatch):
    monkeypatch.setattr(smart_life, "MAX_INDEX_CHARS", 30)
    result = index(make_pdf(["a" * 20, "b" * 20, "c" * 20]))
    assert result["truncated"] and result["pages"] == 2
    assert len(index.memory.docs[0]["text"]) == 30


@pytest.mark.parametrize("raw,word", [
    (make_pdf(["segredo"], password="abc"), "palavra-passe"),
    (make_pdf(["", ""]), "digitaliza"),
    (b"isto nao e um pdf", "danificado"),
])
def test_what_cannot_be_read_says_why_and_indexes_nothing(index, raw, word):
    result = index(raw)
    assert word in result["error"] and "success" not in result and not index.memory.docs


def test_owner_only_protection_still_opens(index):
    assert index(make_pdf(["texto livre"], password=""))["success"]


def test_a_memory_that_fails_is_not_reported_as_indexed(index):
    index.memory.ok = False
    assert "error" in index(make_pdf(["texto"]))


def test_an_attached_pdf_reads_as_before():
    text, cut = attachments.pdf_text(make_pdf(["Ola", "Mundo"]))
    assert "1]\nOla" in text and "2]\nMundo" in text and cut is False
