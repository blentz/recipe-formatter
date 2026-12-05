"""Plain-text structure format, the editable form of a recipe.

    # Brownies
    > Butter and flour an 8x8-in pan
    > Preheat oven to 350°F (170°C)
    bake 350°F (170°C) 30 to 40 min
      fold in
        mix
          mix
            melt
              4 oz (115 g) unsalted butter
            1 cup (200 g) sugar
          2 large eggs
        1/2 cup (80 g) all-purpose flour

Rules:
  * ``# text``  - the title (first one wins)
  * ``> text``  - a full-width note printed above the table, in order
  * any other line is a node; indent a line under another to make it a child.
    Lines with children are steps; lines without children are ingredients.
  * Blank lines and lines starting with ``//`` are ignored.

Children are listed top to bottom in the order they appear on the card, and a
step's final action is written first (outermost), like a call tree.
"""

from __future__ import annotations

from .model import Node, Recipe


class DSLError(ValueError):
    def __init__(self, line: int, msg: str):
        super().__init__(f"line {line}: {msg}")
        self.line = line


def _indent_width(raw: str) -> int:
    """Leading whitespace width, counting a tab as 4 columns."""
    expanded = raw.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def parse(text: str) -> Recipe:
    recipe = Recipe()
    # Stack of (indent, node); a sentinel at indent -1 holds the forest.
    sentinel = Node("")
    stack: list[tuple[int, Node]] = [(-1, sentinel)]

    for lineno, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if stripped.startswith("#"):
            if not recipe.title:
                recipe.title = stripped.lstrip("#").strip()
            continue
        if stripped.startswith(">"):
            note = stripped[1:].strip()
            if note:
                recipe.notes.append(note)
            continue

        indent = _indent_width(raw)
        popped: int | None = None
        while stack[-1][0] >= indent:
            popped = stack.pop()[0]
        if popped is not None and popped != indent:
            raise DSLError(lineno, "indentation does not match any enclosing level")
        node = Node(stripped)
        stack[-1][1].children.append(node)
        stack.append((indent, node))

    recipe.roots = sentinel.children
    return recipe


def dump(recipe: Recipe, indent: str = "  ") -> str:
    lines: list[str] = []
    if recipe.title:
        lines.append(f"# {recipe.title}")
    for n in recipe.notes:
        lines.append(f"> {n}")

    def walk(node: Node, level: int) -> None:
        lines.append(indent * level + node.text)
        for c in node.children:
            walk(c, level + 1)

    for r in recipe.roots:
        walk(r, 0)
    return "\n".join(lines) + "\n"
