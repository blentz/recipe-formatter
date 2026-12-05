"""Optional LLM-assisted parsing through an Ollama server.

The model is asked to write the structure text format directly; its answer is
validated with the DSL parser and rejected if it doesn't parse or drops
ingredients. Callers fall back to the heuristic parser on any failure.
"""

from __future__ import annotations

import re

import httpx

from . import config, dsl, textparse
from .model import Recipe

SYSTEM = """You convert recipes into a tabular recipe-card tree. Output ONLY the tree, no commentary, no code fences.

Format:
# Title
> Preparation note printed above the table (preheating, greasing pans). One per line.
final step
  earlier step
    ingredient line exactly as given
  ingredient line exactly as given

Rules:
- Indent children two spaces under their parent. Lines with children are steps; lines without children are ingredients.
- Every ingredient appears exactly once, copied verbatim from the ingredient list (quantity included).
- A step's children are the ingredients and earlier steps it combines or acts on, in the order they are added.
- Steps that keep working on the same bowl NEST: each such step contains the previous step as its FIRST child, followed by the new ingredients it adds. Never list sequential steps on one bowl as siblings.
- Only things prepared separately (another bowl, a sauce, a dissolved mixture) appear as sibling steps, inside the step that combines them.
- The last action (e.g. bake, serve) is the outermost, unindented line.
- Step labels are short verb phrases: "melt", "mix", "fold in", "bake 350°F 30 to 40 min", "whisk".
- Ignore anything that is not part of the recipe (jokes, social media text, life stories, nutrition facts).
"""

EXAMPLE_IN = """Brownies
Ingredients: 4 oz butter, 1 cup sugar, 2 eggs, 1/2 cup flour, 1 tsp baking powder, 1/4 tsp salt
Preheat oven to 350F. Melt butter. Mix in sugar. Beat in eggs.
In a separate bowl whisk flour, baking powder and salt. Fold the flour mixture into the batter. Bake 30 minutes."""

EXAMPLE_OUT = """# Brownies
> Preheat oven to 350F
bake 30 min
  fold in
    beat in
      mix
        melt
          4 oz butter
        1 cup sugar
      2 eggs
    whisk
      1/2 cup flour
      1 tsp baking powder
      1/4 tsp salt
"""


class LLMError(RuntimeError):
    pass


def _strip_fences(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"```(?:\w+)?\n(.*?)```", text, flags=re.S)
    return (m.group(1) if m else text).strip("\n") + "\n"


def validate(recipe: Recipe, source_text: str) -> None:
    """Reject output that repeats, drops or invents ingredients."""
    got = [n.text for n in recipe.ingredients()]
    dupes = sorted({t for t in got if got.count(t) > 1})
    if dupes:
        raise LLMError(f"model output repeats ingredients: {', '.join(dupes[:3])}")
    expected = len(textparse.split_sections(source_text)[1])
    if expected and len(got) != expected:
        raise LLMError(f"model output lists {len(got)} ingredients, the recipe has {expected}")


def list_models(url: str | None = None) -> list[str]:
    """Names of the models installed on the Ollama server, sorted."""
    url = (url or config.ollama_url()).rstrip("/")
    if not url:
        raise LLMError("no Ollama URL configured (set RF_OLLAMA_URL)")
    try:
        resp = httpx.get(f"{url}/api/tags", timeout=10)
        resp.raise_for_status()
        return sorted(m["name"] for m in resp.json()["models"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        raise LLMError(f"could not list Ollama models: {e}") from e


def parse_with_llm(text: str, url: str | None = None, model: str | None = None) -> tuple[Recipe, str]:
    url = (url or config.ollama_url()).rstrip("/")
    model = model or config.ollama_model()
    if not url:
        raise LLMError("no Ollama URL configured (set RF_OLLAMA_URL)")
    payload = {
        "model": model,
        "stream": False,
        "think": "low" if model.startswith("gpt-oss") else False,
        # num_predict caps runaway repetition loops; a card is a few hundred tokens.
        "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": 1500,
                    "repeat_penalty": 1.05},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": EXAMPLE_IN},
            {"role": "assistant", "content": EXAMPLE_OUT},
            {"role": "user", "content": text},
        ],
    }
    try:
        resp = httpx.post(f"{url}/api/chat", json=payload, timeout=config.ollama_timeout())
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise LLMError(f"Ollama request failed: {e}") from e

    structure = _strip_fences(content)
    try:
        recipe = dsl.parse(structure)
    except dsl.DSLError as e:
        raise LLMError(f"model output did not parse: {e}") from e
    if not recipe.ingredients():
        raise LLMError("model output had no ingredients")
    validate(recipe, text)
    return recipe, dsl.dump(recipe)
