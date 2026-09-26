"""Dependency-free PDF rendering for the canonical evidence Markdown.

The evidence model and Markdown renderer remain the source of truth. This
module only lays that already-ordered Markdown out on letter-sized PDF pages;
it does not recalculate, rename, or reorder evidence fields.
"""

from __future__ import annotations

import re
import textwrap
import unicodedata


PAGE_WIDTH = 612
PAGE_HEIGHT = 792
MARGIN = 54
BODY_SIZE = 10
BODY_LEADING = 14


def _plain_text(value: str) -> str:
    replacements = {
        "—": "-",
        "–": "-",
        "·": "|",
        "→": "->",
        "“": '"',
        "”": '"',
        "’": "'",
        "…": "...",
    }
    for source, replacement in replacements.items():
        value = value.replace(source, replacement)
    value = unicodedata.normalize("NFKD", value)
    return value.encode("latin-1", "replace").decode("latin-1")


def _escape_pdf(value: str) -> str:
    return _plain_text(value).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _markdown_rows(markdown: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            rows.append(("blank", ""))
        elif line.startswith("# "):
            rows.append(("title", line[2:]))
        elif line.startswith("## "):
            rows.append(("heading", line[3:]))
        elif line.startswith("### "):
            rows.append(("subheading", line[4:]))
        elif line.startswith("> "):
            rows.append(("quote", line[2:]))
        elif line.startswith("- "):
            rows.append(("bullet", line[2:]))
        else:
            rows.append(("body", line))
    return rows


def _strip_inline_markdown(value: str) -> str:
    return re.sub(r"[*_`]", "", value)


def _content_stream(rows: list[tuple[str, str]]) -> list[bytes]:
    pages: list[bytes] = []
    commands: list[str] = []
    y = PAGE_HEIGHT - MARGIN

    def new_page() -> None:
        nonlocal commands, y
        if commands:
            pages.append(("\n".join(commands) + "\n").encode("latin-1"))
        commands = []
        y = PAGE_HEIGHT - MARGIN

    def add_line(text: str, font: str, size: int, x: int, leading: int, color: str = "0 0 0") -> None:
        nonlocal y
        if y < MARGIN + leading:
            new_page()
        commands.extend(
            [
                f"{color} rg",
                "BT",
                f"/{font} {size} Tf",
                f"1 0 0 1 {x} {y} Tm",
                f"({_escape_pdf(_strip_inline_markdown(text))}) Tj",
                "ET",
            ]
        )
        y -= leading

    for kind, value in rows:
        if kind == "blank":
            y -= 7
            continue

        if kind == "title":
            width, font, size, x, leading, color = 62, "F2", 20, MARGIN, 27, "0.22 0.38 0.12"
        elif kind == "heading":
            width, font, size, x, leading, color = 78, "F2", 13, MARGIN, 20, "0.22 0.38 0.12"
        elif kind == "subheading":
            width, font, size, x, leading, color = 88, "F2", 11, MARGIN, 16, "0 0 0"
        elif kind == "quote":
            width, font, size, x, leading, color = 88, "F3", 10, MARGIN + 14, BODY_LEADING, "0.25 0.25 0.25"
        elif kind == "bullet":
            width, font, size, x, leading, color = 88, "F1", BODY_SIZE, MARGIN + 12, BODY_LEADING, "0 0 0"
            value = "- " + value
        else:
            width, font, size, x, leading, color = 96, "F1", BODY_SIZE, MARGIN, BODY_LEADING, "0 0 0"

        wrapped = textwrap.wrap(
            _strip_inline_markdown(value),
            width=width,
            break_long_words=False,
            break_on_hyphens=False,
        ) or [""]
        for chunk in wrapped:
            add_line(chunk, font, size, x, leading, color)

    new_page()
    return pages or [b"0 0 0 rg\n"]


def markdown_to_pdf(markdown: str) -> bytes:
    """Render canonical evidence Markdown to a small, searchable PDF."""

    streams = _content_stream(_markdown_rows(markdown))
    objects: list[bytes | None] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>",
    ]
    page_ids: list[int] = []
    for stream in streams:
        page_id = len(objects) + 1
        content_id = page_id + 1
        page_ids.append(page_id)
        objects.extend([None, None])
        objects[page_id - 1] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("latin-1")
        objects[content_id - 1] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"endstream"
        )

    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        assert body is not None
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("latin-1"))
        pdf.extend(body)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(pdf)
