import pytest

from recipe_formatter import dsl


def test_round_trip(fixture_text):
    src = fixture_text("brownies.txt")
    r = dsl.parse(src)
    assert r.title == "Espresso Brownies"
    assert r.notes == ["Butter and flour an 8x8-in pan", "Preheat oven to 350°F (170°C)"]
    assert len(r.roots) == 1 and r.roots[0].text.startswith("bake")
    assert len(r.ingredients()) == 9
    assert dsl.dump(r) == src


def test_leaves_are_ingredients_and_tabs():
    r = dsl.parse("mix\n\ta\n\tb\nc\n")
    assert [n.text for n in r.roots] == ["mix", "c"]
    assert [n.text for n in r.roots[0].children] == ["a", "b"]
    assert r.roots[1].is_ingredient


def test_ignores_comments_and_blank_lines():
    r = dsl.parse("// hi\n\n# T\n\nx\n")
    assert r.title == "T" and [n.text for n in r.roots] == ["x"]


def test_misaligned_dedent_is_an_error():
    with pytest.raises(dsl.DSLError) as e:
        dsl.parse("a\n    b\n  c\n")
    assert e.value.line == 3


def test_empty():
    r = dsl.parse("")
    assert r.roots == [] and r.title == ""


def test_first_title_wins_and_empty_notes_dropped():
    r = dsl.parse("# One\n# Two\n>\n> kept\nx\n")
    assert r.title == "One" and r.notes == ["kept"]


def test_dump_without_title_or_notes():
    assert dsl.dump(dsl.parse("mix\n  a\n")) == "mix\n  a\n"


def test_tab_counts_as_four_spaces():
    r = dsl.parse("mix\n\ta\n    b\n")
    assert [c.text for c in r.roots[0].children] == ["a", "b"]
