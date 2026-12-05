import io
import xml.etree.ElementTree as ET

import pytest
from PIL import Image
from pypdf import PdfReader

from recipe_formatter import dsl, render


@pytest.fixture
def recipe(fixture_text):
    return dsl.parse(fixture_text("brownies.txt"))


def test_svg_is_valid_and_contains_text(recipe):
    svg = render.render_svg(recipe)
    root = ET.fromstring(svg)
    texts = " ".join(t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text"))
    for word in ("Espresso Brownies", "melt", "fold in", "unsalted butter", "Preheat oven"):
        assert word in texts


def test_escaping():
    svg = render.render_svg(dsl.parse("# A & B <script>\nx\n"))
    ET.fromstring(svg)
    assert "<script>" not in svg


@pytest.mark.parametrize("fmt,magic", [("png", b"\x89PNG"), ("jpg", b"\xff\xd8"), ("pdf", b"%PDF")])
def test_exports(recipe, fmt, magic):
    data = render.export(render.render_svg(recipe), fmt)
    assert data.startswith(magic)


def test_png_scale(recipe):
    card = render.render_card(recipe)
    img = Image.open(io.BytesIO(render.export(card.svg(), "png", scale=2)))
    assert abs(img.width - card.width * 2) <= 2


def test_long_text_wraps_and_grows_rows():
    long = "x " * 200
    card = render.render_card(dsl.parse(f"mix\n  {long}\n  b\n"))
    assert card.width < 700 and card.height > 100


def test_sheets(recipe):
    pages = render.render_sheets([recipe] * 5, per_page=4, page="letter")
    assert len(pages) == 2
    pdf = PdfReader(io.BytesIO(render.sheets_pdf(pages)))
    assert len(pdf.pages) == 2
    w, h = float(pdf.pages[0].mediabox.width), float(pdf.pages[0].mediabox.height)
    assert (round(w), round(h)) == (612, 792)  # 8.5x11 in, in points


def test_sheet_landscape_a4(recipe):
    svg = render.render_sheets([recipe], per_page=2, page="a4", landscape=True)[0]
    root = ET.fromstring(svg)
    assert float(root.get("width")) > float(root.get("height"))


def test_sheet_bad_args(recipe):
    with pytest.raises(ValueError):
        render.render_sheets([recipe], per_page=5)
    with pytest.raises(ValueError):
        render.render_sheets([recipe], page="legal-ish")


def test_title_only_and_empty_recipes():
    titled = render.render_card(dsl.parse("# Just a title\n> and a note\n"))
    assert titled.width == render.MIN_TABLE_W + 2 * (render.MARGIN + render.BORDER_GAP)
    empty = render.render_card(dsl.parse(""))
    assert empty.height > 2 * render.MARGIN
    ET.fromstring(empty.svg())


def test_tall_step_grows_its_rows():
    short = render.render_card(dsl.parse("mix\n  a\n"))
    tall = render.render_card(dsl.parse("bake at a moderate heat until well risen and golden\n  a\n"))
    assert tall.height > short.height


def test_narrow_recipe_widens_ingredient_column():
    card = render.render_card(dsl.parse("mix\n  a\n"))
    assert card.width == render.MIN_TABLE_W + 2 * (render.MARGIN + render.BORDER_GAP)


def test_export_rejects_unknown_format(recipe):
    with pytest.raises(ValueError, match="unsupported"):
        render.export(render.render_svg(recipe), "gif")
    assert render.export("<svg/>", "svg") == b"<svg/>"
    assert render.export(render.render_svg(recipe), "jpeg").startswith(b"\xff\xd8")


@pytest.mark.parametrize("per_page,cut,expect", [(4, True, True), (4, False, False), (1, True, False)])
def test_cut_guides(recipe, per_page, cut, expect):
    page = render.render_sheets([recipe], per_page=per_page, cut_lines=cut)[0]
    assert ("stroke-dasharray" in page) is expect


def test_empty_sheet_is_one_blank_page():
    pages = render.render_sheets([], per_page=2)
    assert len(pages) == 1 and "<g transform" not in pages[0]
