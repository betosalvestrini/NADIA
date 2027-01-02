"""Zero-dependency pure-Python on-demand Markdown-to-PDF 1.4 generator.

Synthesizes PDF bytes strictly in memory only when the user requests a download.
Never writes PDF files to disk and carries 0 MB permanent RAM overhead.
"""

from __future__ import annotations

import re
import textwrap

_UNICODE_REPLACEMENTS: list[tuple[str, str]] = [
    ("\u2014", "--"),  # em dash
    ("\u2013", "-"),   # en dash
    ("\u2018", "'"),
    ("\u2019", "'"),
    ("\u201c", '"'),
    ("\u201d", '"'),
    ("\u2022", "*"),   # bullet
    ("\u00b7", "-"),   # middle dot
    ("\u2026", "..."), # ellipsis
    ("\u2192", "->"),  # right arrow
    ("\u2190", "<-"),  # left arrow
    ("\u00d7", "x"),   # multiplication
    ("\u2713", "[ok]"),
    ("\u2714", "[ok]"),
    ("\u2717", "[x]"),
    ("\u2265", ">="),
    ("\u2264", "<="),
    ("\u00a0", " "),   # nbsp
]

_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_INLINE_FMT_RE = re.compile(r"\*\*([^*]+)\*\*|\*([^*]+)\*|`([^`]+)`")


def _clean_text(text: str) -> str:
    out = str(text or "")
    for src, dst in _UNICODE_REPLACEMENTS:
        out = out.replace(src, dst)
    # Strip inline markdown syntax for clean Type1 rendering
    out = _LINK_RE.sub(r"\1 (\2)", out)
    out = _INLINE_FMT_RE.sub(lambda m: m.group(1) or m.group(2) or m.group(3) or "", out)
    return out.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_line(text: str, *, max_chars: int, subsequent_indent: str = "") -> list[str]:
    clean = _clean_text(text)
    if not clean.strip():
        return [""]
    return textwrap.wrap(
        clean,
        width=max(20, max_chars),
        subsequent_indent=subsequent_indent,
        break_long_words=True,
        break_on_hyphens=True,
    ) or [""]


def _parse_markdown_blocks(md_text: str) -> list[tuple[str, str]]:
    """Parse markdown into simple (kind, text) blocks for PDF layout."""
    blocks: list[tuple[str, str]] = []
    lines = str(md_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    in_code = False
    code_buf: list[str] = []

    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("```"):
            if in_code:
                blocks.append(("code", "\n".join(code_buf)))
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(raw)
            continue
        if not stripped:
            blocks.append(("blank", ""))
            continue
        if re.match(r"^[-*_]{3,}$", stripped):
            blocks.append(("hr", ""))
            continue
        if stripped.startswith("### "):
            blocks.append(("h3", stripped[4:].strip()))
            continue
        if stripped.startswith("## "):
            blocks.append(("h2", stripped[3:].strip()))
            continue
        if stripped.startswith("# "):
            blocks.append(("h1", stripped[2:].strip()))
            continue
        if stripped.startswith(">"):
            blocks.append(("quote", stripped.lstrip(">").strip()))
            continue
        m_ul = re.match(r"^[-*+]\s+(.*)$", stripped)
        if m_ul:
            blocks.append(("bullet", f"- {m_ul.group(1).strip()}"))
            continue
        m_ol = re.match(r"^(\d+\.)\s+(.*)$", stripped)
        if m_ol:
            blocks.append(("bullet", f"{m_ol.group(1)} {m_ol.group(2).strip()}"))
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            # Skip pure separator rows like |---|---|
            if re.match(r"^\|[\s:\-|]+\|$", stripped):
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            blocks.append(("table_row", " | ".join(cells)))
            continue
        blocks.append(("p", stripped))

    if in_code and code_buf:
        blocks.append(("code", "\n".join(code_buf)))
    return blocks


def _serialize_pdf(pages_cmds: list[str], *, footer_title: str) -> bytes:
    """Serialize PDF 1.4 document with Helvetica/Courier Type1 fonts and exact xref table."""
    page_w, page_h = 612, 792
    total_pages = len(pages_cmds)
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    # 1: Catalog, 2: Pages (placeholders updated after page objects are added)
    add_obj(b"")
    add_obj(b"")

    f1 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    f3 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>")
    f4 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    font_dict = f"<< /F1 {f1} 0 R /F2 {f2} 0 R /F3 {f3} 0 R /F4 {f4} 0 R >>".encode("ascii")

    page_ids: list[int] = []
    safe_footer_title = _pdf_escape(_clean_text(footer_title)[:60])

    for idx, cmds in enumerate(pages_cmds, start=1):
        footer = (
            "q\n"
            "0.82 0.82 0.82 RG 0.5 w 54 44 m 558 44 l S\n"
            "0.45 0.45 0.45 rg\n"
            f"BT /F1 8 Tf 54 32 Td (N.A.D.I.A. - {safe_footer_title}) Tj ET\n"
            f"BT /F1 8 Tf 506 32 Td (Page {idx} / {total_pages}) Tj ET\n"
            "Q\n"
        )
        stream_bytes = (cmds + footer).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] "
                f"/Resources << /Font "
            ).encode("ascii")
            + font_dict
            + f" >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buf)


def render_markdown_to_pdf(markdown_text: str, *, title: str = "N.A.D.I.A. Report") -> bytes:
    """Render Markdown text into a clean multi-page PDF 1.4 byte buffer in memory."""
    blocks = _parse_markdown_blocks(markdown_text)
    margin_x = 54
    top_y = 738
    bottom_y = 64
    pages: list[str] = []
    cur_cmds: list[str] = []
    y = top_y

    def flush_page() -> None:
        nonlocal cur_cmds, y
        pages.append("".join(cur_cmds))
        cur_cmds = []
        y = top_y

    def ensure_space(needed: float) -> None:
        if y - needed < bottom_y:
            flush_page()

    def draw_text(
        x: float,
        baseline_y: float,
        font: str,
        size: float,
        text: str,
        rgb: tuple[float, float, float] = (0.12, 0.12, 0.14),
    ) -> None:
        r, g, b = rgb
        esc = _pdf_escape(text)
        cur_cmds.append(
            f"{r:.2f} {g:.2f} {b:.2f} rg BT /{font} {size} Tf "
            f"{x:.1f} {baseline_y:.1f} Td ({esc}) Tj ET\n"
        )

    for kind, content in blocks:
        if kind == "blank":
            y -= 6
            continue
        if kind == "hr":
            ensure_space(14)
            y -= 4
            cur_cmds.append(f"0.78 0.78 0.78 RG 0.7 w {margin_x} {y:.1f} m {558} {y:.1f} l S\n")
            y -= 10
            continue
        if kind == "h1":
            ensure_space(34)
            y -= 6
            for ln in _wrap_line(content, max_chars=48):
                draw_text(margin_x, y, "F2", 18, ln, rgb=(0.08, 0.08, 0.10))
                y -= 23
            cur_cmds.append(
                f"0.91 0.51 0.21 RG 1.2 w {margin_x} {y + 12:.1f} m {558} {y + 12:.1f} l S\n"
            )
            y -= 6
            continue
        if kind == "h2":
            ensure_space(26)
            y -= 8
            for ln in _wrap_line(content, max_chars=62):
                draw_text(margin_x, y, "F2", 13.5, ln, rgb=(0.12, 0.12, 0.16))
                y -= 18
            y -= 2
            continue
        if kind == "h3":
            ensure_space(20)
            y -= 5
            for ln in _wrap_line(content, max_chars=74):
                draw_text(margin_x, y, "F2", 11.5, ln, rgb=(0.18, 0.18, 0.22))
                y -= 16
            continue
        if kind == "quote":
            wrapped = _wrap_line(content, max_chars=82)
            ensure_space(len(wrapped) * 14 + 6)
            cur_cmds.append(
                f"0.91 0.51 0.21 RG 2.0 w {margin_x + 4} {y + 9:.1f} m "
                f"{margin_x + 4} {y - len(wrapped) * 14 + 10:.1f} l S\n"
            )
            for ln in wrapped:
                draw_text(margin_x + 14, y, "F3", 10, ln, rgb=(0.30, 0.30, 0.34))
                y -= 14
            y -= 3
            continue
        if kind == "bullet":
            wrapped = _wrap_line(content, max_chars=84, subsequent_indent="  ")
            for ln in wrapped:
                ensure_space(15)
                draw_text(margin_x + 10, y, "F1", 10.5, ln)
                y -= 14.5
            continue
        if kind == "table_row":
            wrapped = _wrap_line(content, max_chars=88)
            for ln in wrapped:
                ensure_space(14)
                draw_text(margin_x + 4, y, "F4", 9, ln, rgb=(0.16, 0.16, 0.20))
                y -= 13
            continue
        if kind == "code":
            raw_lines = content.split("\n")
            wrapped_code: list[str] = []
            for rl in raw_lines:
                wrapped_code.extend(_wrap_line(rl, max_chars=84) if rl else [""])
            block_h = len(wrapped_code) * 12 + 12
            if block_h < 600:
                ensure_space(block_h)
            else:
                ensure_space(24)
            box_top = y + 9
            y -= 4
            for ln in wrapped_code:
                if y < bottom_y:
                    flush_page()
                    box_top = y + 9
                    y -= 4
                cur_cmds.append(
                    f"0.95 0.95 0.96 rg {margin_x} {y - 3:.1f} {504} {12.5:.1f} re f\n"
                )
                draw_text(margin_x + 8, y, "F4", 8.8, ln, rgb=(0.14, 0.14, 0.18))
                y -= 12
            _ = box_top
            y -= 6
            continue
        # Paragraph
        wrapped = _wrap_line(content, max_chars=88)
        for ln in wrapped:
            ensure_space(15)
            draw_text(margin_x, y, "F1", 10.5, ln)
            y -= 14.5
        y -= 2

    if cur_cmds or not pages:
        flush_page()
    return _serialize_pdf(pages, footer_title=title)
