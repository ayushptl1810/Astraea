"""Dependency-free PDF rendering for the canonical evidence Markdown.

The evidence model and Markdown renderer remain the source of truth. This
module only lays that already-ordered Markdown out on letter-sized PDF pages;
it does not recalculate, rename, or reorder evidence fields.
"""

from __future__ import annotations

import textwrap
import unicodedata


PAGE_WIDTH = 612
PAGE_HEIGHT = 792
MARGIN = 54
BODY_SIZE = 10
BODY_LEADING = 14

UNCERTAINTY_SEVERITY_ORDER = ["blocker", "caveat", "info"]
UNCERTAINTY_SEVERITY_LABELS = {"blocker": "BLOCKER", "caveat": "CAVEAT", "info": "INFO"}
UNCERTAINTY_SEVERITY_COLORS = {"blocker": "0.75 0.25 0.2", "caveat": "0.68 0.48 0.05", "info": "0.35 0.35 0.35"}


# Fonts declare /Encoding /WinAnsiEncoding (cp1252), so "\x95" here is a real
# bullet glyph in the rendered PDF, not a control character — Latin-1 and
# WinAnsi share byte values 0x00-0xFF, they just draw different glyphs for
# 0x80-0x9F, and this module's one and only final encode step is Latin-1.
BULLET = "\x95"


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
        "•": BULLET,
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
        indented = raw_line.startswith("  ")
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
        elif line.startswith("- ") and indented:
            rows.append(("subbullet", line[2:]))
        elif line.startswith("- "):
            rows.append(("bullet", line[2:]))
        else:
            rows.append(("body", line))
    return rows


def _strip_inline_markdown(value: str) -> str:
    # Only "*" is ever emitted as emphasis by the renderer; "_" and "`" show up in
    # real data (satellite pass IDs, disclosure category tags) and must survive intact.
    return value.replace("*", "")


def _format_window(window: list[str] | None) -> str:
    if not window or len(window) < 2:
        return "-"
    try:
        return f"{window[0][11:16]}-{window[1][11:16]} UTC"
    except (IndexError, TypeError):
        return "-"


def _content_stream(
    rows: list[tuple[str, str]],
    detection_map: dict | None = None,
    detection_image_size: tuple[int, int] | None = None,
    attribution_rows: list[dict] | None = None,
    attribution_null_posterior: float | None = None,
    attribution_total: int = 0,
    timeline_rows: list[dict] | None = None,
    repeat_offender_rows: list[dict] | None = None,
    uncertainty_calibration_note: str | None = None,
    uncertainty_disclosures: list[dict] | None = None,
) -> list[bytes]:
    pages: list[bytes] = []
    commands: list[str] = []
    y = PAGE_HEIGHT - MARGIN
    map_drawn = False
    suppress_bullets = False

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

    def add_text(text: str, font: str, size: int, x: int, y_pos: float, color: str = "0 0 0") -> None:
        commands.extend([
            f"{color} rg",
            "BT",
            f"/{font} {size} Tf",
            f"1 0 0 1 {x} {y_pos:.2f} Tm",
            f"({_escape_pdf(text)}) Tj",
            "ET",
        ])

    def draw_detection_image(height: float = 170) -> None:
        """Real Sentinel-1 quicklook crop (via /ImDetect) with the slick polygon
        already baked in by scene_image.render_detection_figure — an actual
        acquisition frame, not a synthetic figure."""
        nonlocal y
        if y < MARGIN + height + 24:
            new_page()
        box_x, box_w = MARGIN, PAGE_WIDTH - 2 * MARGIN
        box_y = y - height
        commands.extend([
            "q",
            f"{box_w:.2f} 0 0 {height:.2f} {box_x} {box_y:.2f} cm",
            "/ImDetect Do",
            "Q",
            "0.6 0.6 0.6 RG", "1 w", f"{box_x} {box_y:.2f} {box_w} {height} re", "S",
        ])
        add_text(
            "Sentinel-1 SAR quicklook crop, detected-slick outline overlaid (real acquisition)",
            "F3", 7, int(box_x), box_y - 12, "0.35 0.35 0.35",
        )
        y = box_y - 24

    def draw_detection_map(geometry: dict, height: float = 130) -> None:
        """Vector-drawn footprint of the detected slick — schematic fallback for
        when the source SAR quicklook isn't available."""
        nonlocal y
        if y < MARGIN + height + 24:
            new_page()
        box_x, box_w = MARGIN, PAGE_WIDTH - 2 * MARGIN
        box_y = y - height
        minlon, minlat, maxlon, maxlat = geometry["bbox"]
        lon_span = max(maxlon - minlon, 1e-9)
        lat_span = max(maxlat - minlat, 1e-9)
        pad = 10

        def to_xy(lon: float, lat: float) -> tuple[float, float]:
            px = box_x + pad + (lon - minlon) / lon_span * (box_w - 2 * pad)
            py = box_y + pad + (lat - minlat) / lat_span * (height - 2 * pad)
            return px, py

        commands.extend(["0.6 0.6 0.6 RG", "1 w", f"{box_x} {box_y} {box_w} {height} re", "S"])
        commands.append("0.15 0.15 0.15 rg")
        has_ring = False
        for ring in geometry.get("rings", []):
            if len(ring) < 3:
                continue
            has_ring = True
            for index, (lon, lat) in enumerate(ring):
                px, py = to_xy(lon, lat)
                commands.append(f"{px:.2f} {py:.2f} {'m' if index == 0 else 'l'}")
            commands.append("h")
        if has_ring:
            commands.append("f")

        add_text(f"{maxlat:.3f}N", "F1", 6, int(box_x) + 3, box_y + height - 9, "0.4 0.4 0.4")
        add_text(f"{minlat:.3f}N", "F1", 6, int(box_x) + 3, box_y + 3, "0.4 0.4 0.4")
        add_text(f"{minlon:.3f}E", "F1", 6, int(box_x) + 3, box_y - 9, "0.4 0.4 0.4")
        add_text(f"{maxlon:.3f}E", "F1", 6, int(box_x + box_w) - 45, box_y - 9, "0.4 0.4 0.4")
        add_text(
            "Detected slick footprint - schematic, not to navigational scale",
            "F3", 7, int(box_x), box_y - 20, "0.35 0.35 0.35",
        )
        y = box_y - 32

    def draw_table(headers: list[str], col_widths: list[int], table_rows: list[list[str]]) -> None:
        nonlocal y
        x0 = MARGIN
        total_width = sum(col_widths)
        row_height, header_height = 15, 17

        def draw_header() -> None:
            nonlocal y
            if y < MARGIN + header_height + row_height:
                new_page()
            top = y
            commands.extend([
                "0.93 0.95 0.93 rg", f"{x0} {top - header_height:.2f} {total_width} {header_height} re", "f",
            ])
            cx = x0
            for header, width in zip(headers, col_widths):
                add_text(header, "F2", 7, cx + 4, top - header_height + 6, "0.22 0.38 0.12")
                cx += width
            commands.extend([
                "0.6 0.6 0.6 RG", "0.75 w",
                f"{x0} {top - header_height:.2f} m", f"{x0 + total_width} {top - header_height:.2f} l", "S",
            ])
            y = top - header_height

        draw_header()
        for index, row_cells in enumerate(table_rows):
            if y < MARGIN + row_height:
                new_page()
                draw_header()
            row_top = y
            if index % 2 == 1:
                commands.extend([
                    "0.97 0.97 0.97 rg", f"{x0} {row_top - row_height:.2f} {total_width} {row_height} re", "f",
                ])
            cx = x0
            for cell, width in zip(row_cells, col_widths):
                max_chars = max(4, int(width / 4.6))
                text = cell if len(cell) <= max_chars else cell[: max_chars - 3] + "..."
                add_text(text, "F1", 8, cx + 4, row_top - row_height + 5, "0 0 0")
                cx += width
            commands.extend([
                "0.85 0.85 0.85 RG", "0.5 w",
                f"{x0} {row_top - row_height:.2f} m", f"{x0 + total_width} {row_top - row_height:.2f} l", "S",
            ])
            y = row_top - row_height
        y -= 8

    def draw_attribution_table() -> None:
        nonlocal y
        if attribution_null_posterior is not None:
            add_line(
                f"Null hypothesis (none of these vessels): posterior {attribution_null_posterior:.3f}",
                "F3", BODY_SIZE, MARGIN, BODY_LEADING, "0.25 0.25 0.25",
            )
            y -= 4
        table_rows = [
            [
                item.get("name") or "unknown",
                str(item.get("mmsi", "")),
                str(item.get("imo")) if item.get("imo") else "-",
                f"{item.get('posterior', 0):.3f}",
                item.get("label") or "",
            ]
            for item in (attribution_rows or [])
        ]
        draw_table(["VESSEL", "MMSI", "IMO", "POSTERIOR", "LABEL"], [138, 85, 85, 78, 118], table_rows)
        remaining = attribution_total - len(attribution_rows or [])
        if remaining > 0:
            note = (
                f"+ {remaining} further low-weight candidate(s). Full ranking and the per-vessel evidence "
                "breakdown (fit, precision/recall, AIS-gap/speed/course priors) are in the linked attribution.json."
            )
            for chunk in textwrap.wrap(note, width=96, break_long_words=False, break_on_hyphens=False):
                add_line(chunk, "F3", BODY_SIZE - 1, MARGIN, BODY_LEADING - 1, "0.35 0.35 0.35")
        y -= 6

    def draw_timeline_table() -> None:
        nonlocal y
        table_rows = [
            [
                item.get("name") or "unknown",
                str(item.get("mmsi", "")),
                _format_window(item.get("window")),
                f"{len(item.get('ais_gaps') or [])} gap(s)" if item.get("ais_gaps") else "none",
            ]
            for item in (timeline_rows or [])
        ]
        draw_table(["VESSEL", "MMSI", "CANDIDATE RELEASE WINDOW", "AIS GAPS"], [130, 85, 160, 129], table_rows)
        y -= 6

    def draw_repeat_offender_table() -> None:
        nonlocal y
        if not repeat_offender_rows:
            add_line(
                "No vessel in this ranking has 2 or more recorded incidents yet.",
                "F3", BODY_SIZE, MARGIN, BODY_LEADING, "0.35 0.35 0.35",
            )
            y -= 6
            return
        table_rows = [
            [
                item.get("name") or "unknown",
                str(item.get("mmsi", "")),
                str(item.get("n_incidents", "")),
                f"{item.get('cumulative_posterior', 0):.2f}",
            ]
            for item in repeat_offender_rows
        ]
        draw_table(["VESSEL", "MMSI", "INCIDENTS", "CUMULATIVE POSTERIOR"], [138, 90, 90, 186], table_rows)
        y -= 6

    def draw_uncertainty_section() -> None:
        """Grouped by severity with a bold header per group, instead of a flat
        `[severity/category] message` bullet dump — the severity a disclosure
        carries should be the first thing that's visible, not buried in brackets."""
        nonlocal y
        if uncertainty_calibration_note:
            for chunk in textwrap.wrap(
                uncertainty_calibration_note, width=96, break_long_words=False, break_on_hyphens=False
            ):
                add_line(chunk, "F3", BODY_SIZE, MARGIN, BODY_LEADING, "0.35 0.35 0.35")
            y -= 4

        grouped: dict[str, list[dict]] = {}
        for item in uncertainty_disclosures or []:
            grouped.setdefault(item.get("severity") or "info", []).append(item)
        order = [*UNCERTAINTY_SEVERITY_ORDER, *(s for s in grouped if s not in UNCERTAINTY_SEVERITY_ORDER)]
        for severity in order:
            items = grouped.get(severity)
            if not items:
                continue
            if y < MARGIN + BODY_LEADING * 2:
                new_page()
            color = UNCERTAINTY_SEVERITY_COLORS.get(severity, "0.35 0.35 0.35")
            label = UNCERTAINTY_SEVERITY_LABELS.get(severity, severity.upper())
            add_line(f"{label} ({len(items)})", "F2", BODY_SIZE, MARGIN, BODY_LEADING, color)
            for item in items:
                category = (item.get("category") or "").replace("_", " ")
                message = item.get("message") or ""
                text = f"• {category}: {message}" if category else f"• {message}"
                for chunk in textwrap.wrap(text, width=90, break_long_words=False, break_on_hyphens=False):
                    add_line(chunk, "F1", BODY_SIZE, MARGIN + 12, BODY_LEADING, "0 0 0")
            y -= 4

    for kind, value in rows:
        if kind == "heading":
            suppress_bullets = False

        if suppress_bullets and kind in ("blank", "bullet", "subbullet"):
            continue

        if kind == "blank":
            y -= 7
            continue

        if kind == "heading" and value == "Attribution" and not map_drawn:
            if detection_image_size is not None:
                draw_detection_image()
                map_drawn = True
            elif detection_map:
                draw_detection_map(detection_map)
                map_drawn = True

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
            value = "• " + value
        elif kind == "subbullet":
            width, font, size, x, leading, color = 80, "F3", BODY_SIZE - 1, MARGIN + 26, BODY_LEADING - 1, "0.35 0.35 0.35"
            value = "• " + value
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

        if kind == "heading" and value == "Attribution" and attribution_rows is not None:
            draw_attribution_table()
            suppress_bullets = True
        elif kind == "heading" and value == "Timeline" and timeline_rows is not None:
            draw_timeline_table()
            suppress_bullets = True
        elif kind == "heading" and value == "Repeat-offender history" and repeat_offender_rows is not None:
            draw_repeat_offender_table()
            suppress_bullets = True
        elif kind == "heading" and value == "Uncertainty" and uncertainty_disclosures is not None:
            draw_uncertainty_section()
            suppress_bullets = True

    new_page()
    return pages or [b"0 0 0 rg\n"]


def _add_footers(streams: list[bytes], doc_id: str | None) -> list[bytes]:
    if not doc_id:
        return streams
    total = len(streams)
    out = []
    for index, stream in enumerate(streams, start=1):
        footer = (
            f"0.4 0.4 0.4 rg\nBT\n/F1 8 Tf\n1 0 0 1 {MARGIN} {MARGIN - 24} Tm\n"
            f"({_escape_pdf(doc_id)}  |  Page {index} of {total}) Tj\nET\n"
        ).encode("latin-1")
        out.append(stream + footer)
    return out


def markdown_to_pdf(
    markdown: str,
    doc_id: str | None = None,
    detection_map: dict | None = None,
    detection_image: bytes | None = None,
    detection_image_size: tuple[int, int] | None = None,
    attribution_rows: list[dict] | None = None,
    attribution_null_posterior: float | None = None,
    attribution_total: int = 0,
    timeline_rows: list[dict] | None = None,
    repeat_offender_rows: list[dict] | None = None,
    uncertainty_calibration_note: str | None = None,
    uncertainty_disclosures: list[dict] | None = None,
) -> bytes:
    """Render canonical evidence Markdown to a small, searchable PDF.

    `doc_id` (e.g. an incident/case ID) is stamped as a footer with page
    numbers on every page, matching standard evidentiary document control.
    `detection_image` (JPEG bytes) + `detection_image_size` embed a real
    Sentinel-1 quicklook crop with the slick overlaid, supporting the
    area-delineation evidence real claims ask for alongside imagery. Falls
    back to a `detection_map` (`{"bbox": [...], "rings": [...]}`) schematic
    vector figure when no source imagery is available.
    `attribution_rows`/`timeline_rows`/`repeat_offender_rows` (lists of
    vessel dicts) replace the corresponding markdown bullet lists with proper
    tables — a wall of 30 near-identical bullets is unreadable; a ranked
    table isn't. `uncertainty_disclosures` replaces the flat
    `[severity/category] message` bullet dump with severity-grouped, bold
    headed sections.
    """

    image_size = detection_image_size if detection_image is not None else None
    streams = _add_footers(
        _content_stream(
            _markdown_rows(markdown),
            detection_map,
            image_size,
            attribution_rows,
            attribution_null_posterior,
            attribution_total,
            timeline_rows,
            repeat_offender_rows,
            uncertainty_calibration_note,
            uncertainty_disclosures,
        ),
        doc_id,
    )
    objects: list[bytes | None] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique /Encoding /WinAnsiEncoding >>",
    ]
    image_object_id: int | None = None
    if detection_image is not None and detection_image_size is not None:
        width, height = detection_image_size
        image_object_id = len(objects) + 1
        objects.append(
            (
                f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                f"/Length {len(detection_image)} >>\nstream\n"
            ).encode("latin-1")
            + detection_image
            + b"\nendstream"
        )
    xobject_resource = f" /XObject << /ImDetect {image_object_id} 0 R >>" if image_object_id else ""

    page_ids: list[int] = []
    for stream in streams:
        page_id = len(objects) + 1
        content_id = page_id + 1
        page_ids.append(page_id)
        objects.extend([None, None])
        objects[page_id - 1] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >>{xobject_resource} >> "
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
