"""Turn a recipe tree into grid cells.

Ingredients occupy column 0, one row each, in depth-first order. A step sits in
column ``depth`` (1 + its deepest child) and spans the rows of all ingredients
beneath it. When a child is shallower than ``step column - 1`` the gap between
them is a blank "filler" cell, exactly like the empty boxes in a classic
tabular recipe card.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Node, Recipe


@dataclass(frozen=True)
class Cell:
    row0: int
    row1: int  # inclusive
    col0: int
    col1: int  # inclusive
    text: str
    kind: str  # "ingredient" | "step" | "filler"


@dataclass
class Grid:
    nrows: int
    ncols: int
    cells: list[Cell]


def layout(recipe: Recipe) -> Grid:
    cells: list[Cell] = []
    ncols = 1 + max((r.depth() for r in recipe.roots), default=0)
    row = 0

    def place(node: Node) -> tuple[int, int, int]:
        """Place node; return (row0, row1, column)."""
        nonlocal row
        if node.is_ingredient:
            r = row
            row += 1
            cells.append(Cell(r, r, 0, 0, node.text, "ingredient"))
            return r, r, 0
        spans = [place(c) for c in node.children]
        col = 1 + max(s[2] for s in spans)
        for r0, r1, ccol in spans:
            if ccol < col - 1:
                cells.append(Cell(r0, r1, ccol + 1, col - 1, "", "filler"))
        r0, r1 = spans[0][0], spans[-1][1]
        cells.append(Cell(r0, r1, col, col, node.text, "step"))
        return r0, r1, col

    for root in recipe.roots:
        r0, r1, col = place(root)
        if col < ncols - 1:
            cells.append(Cell(r0, r1, col + 1, ncols - 1, "", "filler"))

    return Grid(nrows=row, ncols=ncols, cells=cells)
