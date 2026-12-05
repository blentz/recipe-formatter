"""Render recipes as SVG cards and convert them to PNG, JPG and PDF.

Sheets place several cards on each printable page (Letter or A4), scaled to fit
their slot, with optional dashed cut guides.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .layout import Cell, layout
from .model import Recipe
from .textmetrics import longest_word, text_width, wrap

FONT_FAMILY = "Liberation Sans, Arial, Helvetica, sans-serif"
FONT_SIZE = 13.0
TITLE_SIZE = 16.0
LINE_H = 16.0
TITLE_LINE_H = 20.0
PAD_X = 6.0
PAD_Y = 4.0
ING_MAX_W = 250.0  # max text width of the ingredient column
STEP_MAX_W = 96.0  # max text width of a step column
STEP_MIN_W = 24.0
MIN_TABLE_W = 380.0
MARGIN = 10.0  # outside the double border
BORDER_GAP = 3.0  # between the two lines of the double border

INK = "#222"
PAPER = "#fffef9"
TITLE_FILL = "#eef3e2"
FRAME = "#5a7a2e"

FORMATS = ("svg", "png", "jpg", "pdf")


@dataclass
class Card:
    """A rendered card: SVG body markup (no <svg> wrapper) plus its size."""

    body: str
    width: float
    height: float

    def svg(self) -> str:
        w, h = _fmt(self.width), _fmt(self.height)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}">\n{self.body}</svg>\n'
        )


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _text_block(
    lines: list[str],
    x: float,
    y_top: float,
    height: float,
    anchor: str,
    size: float = FONT_SIZE,
    line_h: float = LINE_H,
    bold: bool = False,
) -> str:
    """Lines vertically centred in [y_top, y_top+height]."""
    block_h = len(lines) * line_h
    y0 = y_top + (height - block_h) / 2
    weight = ' font-weight="bold"' if bold else ""
    out = []
    for i, line in enumerate(lines):
        # Baseline at ~78% of line height looks centred for Helvetica metrics.
        by = y0 + i * line_h + line_h * 0.76
        out.append(
            f'<text x="{_fmt(x)}" y="{_fmt(by)}" text-anchor="{anchor}" '
            f'font-size="{_fmt(size)}"{weight}>{escape(line)}</text>'
        )
    return "\n".join(out)


def render_card(recipe: Recipe) -> Card:
    grid = layout(recipe)

    # --- column widths -----------------------------------------------------
    col_text_w = [0.0] * grid.ncols
    for c in grid.cells:
        if c.kind == "ingredient":
            natural = text_width(c.text, FONT_SIZE)
            col_text_w[0] = max(col_text_w[0], min(natural, ING_MAX_W),
                                longest_word(c.text, FONT_SIZE))
        elif c.kind == "step":
            natural = text_width(c.text, FONT_SIZE)
            want = max(min(natural, STEP_MAX_W), min(longest_word(c.text, FONT_SIZE), STEP_MAX_W * 1.4))
            col_text_w[c.col0] = max(col_text_w[c.col0], want)
    for i in range(1, grid.ncols):
        col_text_w[i] = max(col_text_w[i], STEP_MIN_W)
    col_w = [w + 2 * PAD_X for w in col_text_w]

    table_w = sum(col_w) if grid.nrows else 0.0
    if table_w < MIN_TABLE_W:
        extra = MIN_TABLE_W - table_w
        if grid.nrows:
            col_w[0] += extra
        table_w = MIN_TABLE_W

    col_x = [0.0]
    for w in col_w:
        col_x.append(col_x[-1] + w)

    def cell_text_w(c: Cell) -> float:
        return col_x[c.col1 + 1] - col_x[c.col0] - 2 * PAD_X

    # --- row heights ---------------------------------------------------------
    wrapped: dict[int, list[str]] = {}
    row_h = [LINE_H + 2 * PAD_Y] * grid.nrows
    for i, c in enumerate(grid.cells):
        if c.kind == "filler":
            continue
        lines = wrap(c.text, cell_text_w(c), FONT_SIZE)
        wrapped[i] = lines
        if c.kind == "ingredient":
            row_h[c.row0] = max(row_h[c.row0], len(lines) * LINE_H + 2 * PAD_Y)
    steps = sorted(
        (i for i, c in enumerate(grid.cells) if c.kind == "step"),
        key=lambda i: grid.cells[i].row1 - grid.cells[i].row0,
    )
    for i in steps:
        c = grid.cells[i]
        need = len(wrapped[i]) * LINE_H + 2 * PAD_Y
        have = sum(row_h[c.row0 : c.row1 + 1])
        if need > have:
            n = c.row1 - c.row0 + 1
            for r in range(c.row0, c.row1 + 1):
                row_h[r] += (need - have) / n

    # --- header (title + notes) ---------------------------------------------
    header: list[tuple[list[str], float, bool]] = []  # (lines, height, is_title)
    if recipe.title:
        tl = wrap(recipe.title, table_w - 2 * PAD_X, TITLE_SIZE, bold=True)
        header.append((tl, len(tl) * TITLE_LINE_H + 2 * PAD_Y + 2, True))
    for note in recipe.notes:
        nl = wrap(note, table_w - 2 * PAD_X, FONT_SIZE)
        header.append((nl, len(nl) * LINE_H + 2 * PAD_Y, False))
    header_h = sum(h for _, h, _ in header)

    ox = oy = MARGIN + BORDER_GAP  # table origin
    table_h = header_h + sum(row_h)
    if table_h == 0:
        header.append(([""], LINE_H + 2 * PAD_Y, False))
        table_h = header_h = LINE_H + 2 * PAD_Y
    width = table_w + 2 * (MARGIN + BORDER_GAP)
    height = table_h + 2 * (MARGIN + BORDER_GAP)

    row_y = [oy + header_h]
    for h in row_h:
        row_y.append(row_y[-1] + h)

    parts: list[str] = [
        f'<g font-family="{FONT_FAMILY}" fill="{INK}">',
        f'<rect x="0" y="0" width="{_fmt(width)}" height="{_fmt(height)}" fill="white"/>',
        f'<rect x="{_fmt(ox)}" y="{_fmt(oy)}" width="{_fmt(table_w)}" height="{_fmt(table_h)}" '
        f'fill="{PAPER}"/>',
    ]

    # header rows
    y = oy
    for lines, h, is_title in header:
        if is_title:
            parts.append(
                f'<rect x="{_fmt(ox)}" y="{_fmt(y)}" width="{_fmt(table_w)}" height="{_fmt(h)}" '
                f'fill="{TITLE_FILL}" stroke="{INK}" stroke-width="1"/>'
            )
            parts.append(_text_block(lines, ox + table_w / 2, y, h, "middle",
                                     TITLE_SIZE, TITLE_LINE_H, bold=True))
        else:
            parts.append(
                f'<rect x="{_fmt(ox)}" y="{_fmt(y)}" width="{_fmt(table_w)}" height="{_fmt(h)}" '
                f'fill="none" stroke="{INK}" stroke-width="1"/>'
            )
            parts.append(_text_block(lines, ox + table_w / 2, y, h, "middle"))
        y += h

    # grid cells
    for i, c in enumerate(grid.cells):
        x0 = ox + col_x[c.col0]
        x1 = ox + col_x[c.col1 + 1]
        y0, y1 = row_y[c.row0], row_y[c.row1 + 1]
        parts.append(
            f'<rect x="{_fmt(x0)}" y="{_fmt(y0)}" width="{_fmt(x1 - x0)}" height="{_fmt(y1 - y0)}" '
            f'fill="none" stroke="{INK}" stroke-width="1"/>'
        )
        if c.kind == "ingredient":
            parts.append(_text_block(wrapped[i], x0 + PAD_X, y0, y1 - y0, "start"))
        elif c.kind == "step":
            parts.append(_text_block(wrapped[i], (x0 + x1) / 2, y0, y1 - y0, "middle"))

    # double frame
    parts.append(
        f'<rect x="{_fmt(ox)}" y="{_fmt(oy)}" width="{_fmt(table_w)}" height="{_fmt(table_h)}" '
        f'fill="none" stroke="{FRAME}" stroke-width="1.6"/>'
    )
    parts.append(
        f'<rect x="{_fmt(MARGIN)}" y="{_fmt(MARGIN)}" width="{_fmt(table_w + 2 * BORDER_GAP)}" '
        f'height="{_fmt(table_h + 2 * BORDER_GAP)}" fill="none" stroke="{FRAME}" stroke-width="1.6"/>'
    )
    parts.append("</g>")
    return Card(body="\n".join(parts) + "\n", width=width, height=height)


def render_svg(recipe: Recipe) -> str:
    return render_card(recipe).svg()


# --- raster / pdf conversion -----------------------------------------------


def svg_to_png(svg: str, scale: float = 2.0) -> bytes:
    import cairosvg

    return cairosvg.svg2png(bytestring=svg.encode(), scale=scale, background_color="white")


def svg_to_jpg(svg: str, scale: float = 2.0, quality: int = 92) -> bytes:
    from PIL import Image

    img = Image.open(io.BytesIO(svg_to_png(svg, scale))).convert("RGB")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, dpi=(96 * scale, 96 * scale))
    return out.getvalue()


def svg_to_pdf(svg: str) -> bytes:
    import cairosvg

    return cairosvg.svg2pdf(bytestring=svg.encode())


def export(svg: str, fmt: str, scale: float = 2.0) -> bytes:
    fmt = fmt.lower()
    if fmt == "svg":
        return svg.encode()
    if fmt == "png":
        return svg_to_png(svg, scale)
    if fmt in ("jpg", "jpeg"):
        return svg_to_jpg(svg, scale)
    if fmt == "pdf":
        return svg_to_pdf(svg)
    raise ValueError(f"unsupported format: {fmt}")


MEDIA_TYPES = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "pdf": "application/pdf",
}


# --- multi-card sheets ---------------------------------------------------------

PAGE_SIZES = {  # CSS px at 96 dpi, portrait
    "letter": (816.0, 1056.0),
    "a4": (793.7, 1122.5),
}
GRIDS = {1: (1, 1), 2: (1, 2), 3: (1, 3), 4: (2, 2), 6: (2, 3), 8: (2, 4)}
PAGE_MARGIN = 36.0  # 0.375 in
SLOT_GAP = 16.0
MAX_SCALE = 1.5


def render_sheets(
    recipes: list[Recipe],
    per_page: int = 4,
    page: str = "letter",
    landscape: bool = False,
    cut_lines: bool = True,
) -> list[str]:
    """Return one SVG string per page."""
    if per_page not in GRIDS:
        raise ValueError(f"per_page must be one of {sorted(GRIDS)}")
    if page not in PAGE_SIZES:
        raise ValueError(f"page must be one of {sorted(PAGE_SIZES)}")
    pw, ph = PAGE_SIZES[page]
    cols, rows = GRIDS[per_page]
    if landscape:
        pw, ph = ph, pw
        cols, rows = rows, cols
    slot_w = (pw - 2 * PAGE_MARGIN - (cols - 1) * SLOT_GAP) / cols
    slot_h = (ph - 2 * PAGE_MARGIN - (rows - 1) * SLOT_GAP) / rows

    cards = [render_card(r) for r in recipes]
    pages: list[str] = []
    for start in range(0, max(len(cards), 1), per_page):
        chunk = cards[start : start + per_page]
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(pw)}" height="{_fmt(ph)}" '
            f'viewBox="0 0 {_fmt(pw)} {_fmt(ph)}">',
            f'<rect width="{_fmt(pw)}" height="{_fmt(ph)}" fill="white"/>',
        ]
        for idx, card in enumerate(chunk):
            cx = PAGE_MARGIN + (idx % cols) * (slot_w + SLOT_GAP)
            cy = PAGE_MARGIN + (idx // cols) * (slot_h + SLOT_GAP)
            if cut_lines and per_page > 1:
                parts.append(
                    f'<rect x="{_fmt(cx)}" y="{_fmt(cy)}" width="{_fmt(slot_w)}" '
                    f'height="{_fmt(slot_h)}" fill="none" stroke="#bbb" stroke-width="0.6" '
                    f'stroke-dasharray="4 3"/>'
                )
            s = min(slot_w / card.width, slot_h / card.height, MAX_SCALE)
            tx = cx + (slot_w - card.width * s) / 2
            ty = cy + (slot_h - card.height * s) / 2
            parts.append(
                f'<g transform="translate({_fmt(tx)} {_fmt(ty)}) scale({s:.4f})">\n'
                f"{card.body}</g>"
            )
        parts.append("</svg>\n")
        pages.append("\n".join(parts))
    return pages


def sheets_pdf(pages: list[str]) -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for svg in pages:
        for p in PdfReader(io.BytesIO(svg_to_pdf(svg))).pages:
            writer.add_page(p)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
