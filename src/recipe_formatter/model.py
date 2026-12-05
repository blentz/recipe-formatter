"""Recipe data model.

A recipe is a title, a list of full-width preparation notes (e.g. "Preheat oven
to 350°F"), and a forest of nodes. Leaf nodes are ingredients; inner nodes are
steps that combine or act on their children. This is the tabular
"cooking for engineers" layout: ingredients down the left, each step a cell
spanning the rows of everything it combines.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Node:
    text: str
    children: list[Node] = field(default_factory=list)

    @property
    def is_ingredient(self) -> bool:
        return not self.children

    def leaves(self) -> list[Node]:
        if not self.children:
            return [self]
        out: list[Node] = []
        for c in self.children:
            out.extend(c.leaves())
        return out

    def depth(self) -> int:
        """0 for an ingredient, else 1 + deepest child."""
        if not self.children:
            return 0
        return 1 + max(c.depth() for c in self.children)


@dataclass
class Recipe:
    title: str = ""
    notes: list[str] = field(default_factory=list)
    roots: list[Node] = field(default_factory=list)

    def ingredients(self) -> list[Node]:
        out: list[Node] = []
        for r in self.roots:
            out.extend(r.leaves())
        return out
