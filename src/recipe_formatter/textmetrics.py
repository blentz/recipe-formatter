"""Font-file-free text measurement and word wrapping.

Uses Helvetica advance widths (Adobe core-14 AFM, 1/1000 em). Arial and
Liberation Sans are metric-compatible, so the SVG renders the same wherever one
of them is installed.
"""

from __future__ import annotations

_ASCII = (
    # 32..126
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
_EXTRA = {
    "°": 400, "½": 834, "¼": 834, "¾": 834, "⅓": 834, "⅔": 834, "⅛": 834,
    "–": 556, "—": 1000, "’": 222, "‘": 222, "“": 333, "”": 333, "×": 584,
    "é": 556, "è": 556, "ñ": 556, "ü": 556, "ö": 556, "ä": 556, "…": 1000,
}
BOLD_FACTOR = 1.08


def char_width(ch: str) -> int:
    o = ord(ch)
    if 32 <= o <= 126:
        return _ASCII[o - 32]
    return _EXTRA.get(ch, 600)


def text_width(text: str, size: float, bold: bool = False) -> float:
    w = sum(char_width(c) for c in text) * size / 1000.0
    return w * BOLD_FACTOR if bold else w


def _break_word(word: str, max_w: float, size: float, bold: bool) -> list[str]:
    parts: list[str] = []
    cur = ""
    for ch in word:
        if cur and text_width(cur + ch, size, bold) > max_w:
            parts.append(cur)
            cur = ch
        else:
            cur += ch
    parts.append(cur)  # word is non-empty, so cur is too
    return parts


def wrap(text: str, max_w: float, size: float, bold: bool = False) -> list[str]:
    """Greedy word wrap. Words longer than max_w are broken by character."""
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            pieces = (
                _break_word(word, max_w, size, bold)
                if text_width(word, size, bold) > max_w
                else [word]
            )
            for piece in pieces:
                cand = f"{cur} {piece}" if cur else piece
                if cur and text_width(cand, size, bold) > max_w:
                    lines.append(cur)
                    cur = piece
                else:
                    cur = cand
        lines.append(cur)
    return lines or [""]


def longest_word(text: str, size: float, bold: bool = False) -> float:
    return max((text_width(w, size, bold) for w in text.split()), default=0.0)
