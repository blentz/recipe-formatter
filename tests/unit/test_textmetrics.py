from recipe_formatter.textmetrics import (
    BOLD_FACTOR, char_width, longest_word, text_width, wrap,
)


def test_char_widths():
    assert char_width("i") == 222 and char_width("W") == 944
    assert char_width("°") == 400  # known extra
    assert char_width("漢") == 600  # unknown falls back


def test_text_width_and_bold():
    assert text_width("ab", 10) == (556 + 556) / 100
    assert text_width("ab", 10, bold=True) == text_width("ab", 10) * BOLD_FACTOR


def test_wrap_greedy():
    assert wrap("one two three", text_width("one two", 10), 10) == ["one two", "three"]
    assert wrap("a\nb", 1000, 10) == ["a", "b"]
    assert wrap("", 100, 10) == [""]


def test_wrap_breaks_overlong_words():
    lines = wrap("x" + "W" * 30 + " y", 60, 10)
    assert all(text_width(line, 10) <= 60 for line in lines[:-1])
    assert "".join(lines).replace(" ", "") == "x" + "W" * 30 + "y"


def test_longest_word():
    assert longest_word("a WWW bb", 10) == text_width("WWW", 10)
    assert longest_word("", 10) == 0.0
