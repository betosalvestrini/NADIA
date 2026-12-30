"""Zero-bloat local document extraction (TXT/MD/CSV/DOCX/PDF + transient OCR images)."""

from __future__ import annotations

import csv
import io
import re
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from pydantic import BaseModel

TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".rst",
        ".log",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".py",
        ".js",
        ".ts",
        ".tsx",
        ".jsx",
        ".html",
        ".css",
        ".sql",
        ".sh",
        ".ps1",
        ".xml",
    }
)
CSV_EXTENSIONS: frozenset[str] = frozenset({".csv", ".tsv"})
IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
)
SUPPORTED_DOC_EXTENSIONS: frozenset[str] = (
    TEXT_EXTENSIONS | CSV_EXTENSIONS | IMAGE_EXTENSIONS | frozenset({".pdf", ".docx"})
)

_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", flags=re.S)
_PDF_BT_ET_RE = re.compile(rb"BT\b(.*?)ET\b", flags=re.S)
_PDF_STR_OP_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj|\[(.*?)\]\s*TJ", flags=re.S)
_PDF_PAREN_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)")
_PDF_OCTAL_RE = re.compile(rb"\\([0-7]{1,3})")


class ExtractedChunk(BaseModel):
    """Single citation-tagged text chunk extracted from a local file."""

    locator: str
    content: str


def _chunk_lines(
    lines: list[str],
    *,
    max_chars: int = 900,
    overlap_chars: int = 120,
) -> list[ExtractedChunk]:
    """Chunk plain lines into overlapping line-range slices."""
    if not lines:
        return []
    chunks: list[ExtractedChunk] = []
    start_idx = 0
    total = len(lines)
    while start_idx < total:
        buf: list[str] = []
        size = 0
        end_idx = start_idx
        while end_idx < total:
            ln = lines[end_idx]
            added = len(ln) + 1
            if buf and size + added > max_chars:
                break
            buf.append(ln)
            size += added
            end_idx += 1
        text = "\n".join(buf).strip()
        if text:
            loc = f"L{start_idx + 1}" if end_idx == start_idx + 1 else f"L{start_idx + 1}-{end_idx}"
            chunks.append(ExtractedChunk(locator=loc, content=text))
        if end_idx >= total:
            break
        # Step back by overlap_chars (at least 1 line forward guaranteed).
        back = 0
        kept = 0
        while end_idx - back - 1 > start_idx and kept < overlap_chars:
            back += 1
            kept += len(lines[end_idx - back]) + 1
        start_idx = max(start_idx + 1, end_idx - back)
    return chunks


def _chunk_text_block(
    text: str,
    *,
    base_locator: str,
    max_chars: int = 900,
    overlap_chars: int = 120,
) -> list[ExtractedChunk]:
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [ExtractedChunk(locator=base_locator, content=cleaned)]
    out: list[ExtractedChunk] = []
    pos = 0
    part = 1
    while pos < len(cleaned):
        end = min(len(cleaned), pos + max_chars)
        if end < len(cleaned):
            ws = cleaned.rfind(" ", pos + max_chars // 2, end)
            if ws > pos:
                end = ws
        piece = cleaned[pos:end].strip()
        if piece:
            out.append(ExtractedChunk(locator=f"{base_locator}#{part}", content=piece))
            part += 1
        if end >= len(cleaned):
            break
        pos = max(pos + 1, end - overlap_chars)
    return out


def _extract_csv_chunks(
    text: str, *, delimiter: str = ",", rows_per_chunk: int = 25
) -> list[ExtractedChunk]:
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        return []
    header = " | ".join(c.strip() for c in rows[0])
    body = rows[1:]
    if not body:
        return [ExtractedChunk(locator="row 1", content=header)]
    chunks: list[ExtractedChunk] = []
    for i in range(0, len(body), rows_per_chunk):
        batch = body[i : i + rows_per_chunk]
        lines = [header, *(" | ".join(c.strip() for c in r) for r in batch)]
        r_start = i + 2
        r_end = i + len(batch) + 1
        loc = f"row {r_start}" if r_start == r_end else f"rows {r_start}-{r_end}"
        chunks.append(ExtractedChunk(locator=loc, content="\n".join(lines)))
    return chunks


def _extract_docx_chunks(data: bytes) -> list[ExtractedChunk]:
    """Extract paragraph and table text from DOCX via stdlib zipfile + ElementTree."""
    paragraphs: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "word/document.xml" not in zf.namelist():
            return []
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns_w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for p in root.iter(f"{ns_w}p"):
        parts = [t.text for t in p.iter(f"{ns_w}t") if t.text]
        line = "".join(parts).strip()
        if line:
            paragraphs.append(line)
    return _chunk_lines(paragraphs)


def _unescape_pdf_bytes(raw: bytes) -> str:
    raw = _PDF_OCTAL_RE.sub(lambda m: bytes([int(m.group(1), 8) & 0xFF]), raw)
    raw = (
        raw.replace(rb"\n", b"\n")
        .replace(rb"\r", b"\r")
        .replace(rb"\t", b"\t")
        .replace(rb"\b", b"\b")
        .replace(rb"\f", b"\f")
        .replace(rb"\(", b"(")
        .replace(rb"\)", b")")
        .replace(rb"\\", b"\\")
    )
    return raw.decode("latin-1", errors="replace")


def _extract_pdf_text_stdlib(data: bytes) -> list[tuple[int, str]]:
    """Pure-Python fallback extractor for FlateDecode / plain-text PDF content streams."""
    pages: list[tuple[int, str]] = []
    page_num = 0
    for m in _PDF_STREAM_RE.finditer(data):
        stream_data = m.group(1)
        decoded: bytes | None = None
        try:
            decoded = zlib.decompress(stream_data)
        except zlib.error:
            if b"BT" in stream_data and (b"Tj" in stream_data or b"TJ" in stream_data):
                decoded = stream_data
        if not decoded or b"BT" not in decoded:
            continue
        texts: list[str] = []
        for bt in _PDF_BT_ET_RE.finditer(decoded):
            block = bt.group(1)
            for op in _PDF_STR_OP_RE.finditer(block):
                if op.group(1) is not None:
                    texts.append(_unescape_pdf_bytes(op.group(1)))
                elif op.group(2) is not None:
                    pieces = [
                        _unescape_pdf_bytes(pm.group(1))
                        for pm in _PDF_PAREN_RE.finditer(op.group(2))
                    ]
                    if pieces:
                        texts.append("".join(pieces))
        joined = " ".join(t.strip() for t in texts if t.strip())
        joined = re.sub(r"\s+", " ", joined).strip()
        if joined:
            page_num += 1
            pages.append((page_num, joined))
    return pages


def _extract_pdf_chunks(data: bytes) -> list[ExtractedChunk]:
    pages: list[tuple[int, str]] = []
    try:
        import pypdf  # type: ignore[import-not-found]

        reader = pypdf.PdfReader(io.BytesIO(data))
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                pages.append((idx, txt))
    except ImportError:
        pages = _extract_pdf_text_stdlib(data)
    except Exception:
        pages = _extract_pdf_text_stdlib(data)

    chunks: list[ExtractedChunk] = []
    for pno, txt in pages:
        chunks.extend(_chunk_text_block(txt, base_locator=f"page {pno}"))
    return chunks


def extract_image_ocr_text(image_path: Path) -> str:
    """Run transient zero-residency OCR on an image file via nadia-vision."""
    try:
        from nadia_vision import SubprocessOcrWorker

        worker = SubprocessOcrWorker()
        res: Any = worker.extract_text(Path(image_path), page_id=Path(image_path).stem)
        if isinstance(res, str):
            return res.strip()
        text = getattr(res, "extracted_text", "") or getattr(res, "text", "") or ""
        return str(text).strip()
    except Exception:
        return ""


def _extract_image_chunks(filename: str, data: bytes) -> list[ExtractedChunk]:
    suffix = Path(filename).suffix.lower() or ".png"
    with tempfile.TemporaryDirectory(prefix="nadia_rag_ocr_") as td:
        tmp_path = Path(td) / f"input{suffix}"
        tmp_path.write_bytes(data)
        txt = extract_image_ocr_text(tmp_path)
    return _chunk_text_block(txt, base_locator="ocr")


def extract_document_chunks(
    filename: str,
    data: bytes,
    *,
    allow_ocr: bool = True,
) -> list[ExtractedChunk]:
    """Extract citation-tagged chunks from supported document/image bytes."""
    ext = Path(filename).suffix.lower()
    if ext in CSV_EXTENSIONS:
        delim = "\t" if ext == ".tsv" else ","
        return _extract_csv_chunks(data.decode("utf-8", errors="replace"), delimiter=delim)
    if ext == ".docx":
        return _extract_docx_chunks(data)
    if ext == ".pdf":
        return _extract_pdf_chunks(data)
    if ext in IMAGE_EXTENSIONS:
        return _extract_image_chunks(filename, data) if allow_ocr else []
    # Default: plain text / Markdown / source code
    text = data.decode("utf-8", errors="replace")
    return _chunk_lines(text.splitlines())
