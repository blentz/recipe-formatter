from recipe_formatter import dsl
from recipe_formatter.layout import Cell, layout


def test_reference_layout(fixture_text):
    g = layout(dsl.parse(fixture_text("brownies.txt")))
    assert (g.nrows, g.ncols) == (9, 6)
    steps = {c.text: c for c in g.cells if c.kind == "step"}
    assert steps["melt"] == Cell(0, 0, 1, 1, "melt", "step")
    assert steps["fold in"] == Cell(0, 8, 4, 4, "fold in", "step")
    assert steps["bake 350°F (170°C) 30 to 40 min"].row1 == 8
    mixes = sorted((c for c in g.cells if c.text == "mix"), key=lambda c: c.col0)
    assert [(m.row0, m.row1, m.col0) for m in mixes] == [(0, 2, 2), (0, 4, 3)]
    fillers = {(c.row0, c.col0, c.col1) for c in g.cells if c.kind == "filler"}
    # sugar waits one column for "mix"; espresso waits two for the second "mix";
    # flour waits three for "fold in".
    assert (1, 1, 1) in fillers and (3, 1, 2) in fillers and (5, 1, 3) in fillers


def test_every_grid_position_covered_once(fixture_text):
    g = layout(dsl.parse(fixture_text("brownies.txt")))
    seen = {}
    for c in g.cells:
        for r in range(c.row0, c.row1 + 1):
            for col in range(c.col0, c.col1 + 1):
                assert (r, col) not in seen
                seen[(r, col)] = c
    assert len(seen) == g.nrows * g.ncols


def test_uneven_roots_get_padded():
    g = layout(dsl.parse("mix\n  stir\n    a\n  b\nc\n"))
    assert g.ncols == 3
    assert Cell(2, 2, 1, 2, "", "filler") in g.cells
