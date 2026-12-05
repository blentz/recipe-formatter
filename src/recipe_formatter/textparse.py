"""Heuristic conversion of pasted, freeform recipe text into a recipe tree.

The pasted text usually has a title, an ingredient list and numbered or
paragraph instructions, along with noise (blog chatter, "Prep time", "Serves 4",
meme captions). The approach:

1. Split into lines, find the ingredient and instruction sections by their
   headers, or failing that, by what each line looks like.
2. Split instructions into sentences. Sentences that set up equipment
   ("Preheat the oven...", "Grease a pan") become notes above the table.
3. For every other sentence, find which ingredients it mentions. The sentence
   becomes a step whose children are those ingredients, plus the mixture that
   holds any ingredient already used, plus the current mixture unless the
   sentence starts a separate bowl. A sentence that mentions no ingredient acts
   on the current mixture ("Bake 30 minutes").
4. The step label is the sentence with the ingredient names removed, so
   "Melt the butter." becomes "Melt".

The result is a best guess; the structure text is meant to be reviewed and
edited before saving.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import Node, Recipe

# --- vocab ------------------------------------------------------------------

ING_HEADERS = re.compile(r"^(for the |)(ingredients?|you will need|you'll need|what you need)\b", re.I)
STEP_HEADERS = re.compile(
    r"^(instructions?|directions?|method|steps?|preparation|how to make( it)?|procedure)\b", re.I
)
SECTION_END = re.compile(r"^(notes?|nutrition|tips?|storage|equipment|video)\b\s*:?\s*$", re.I)
META = re.compile(
    r"^(prep|cook|total|active|inactive|bake|chill|rest)\s*time\b|^(serves|servings|yield|makes|"
    r"calories|course|cuisine|author|keyword|print|pin|rate|jump to)\b",
    re.I,
)

UNICODE_FRACTIONS = "½⅓⅔¼¾⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞"
QTY = rf"(?:\d+(?:[.,/]\d+)?|[{UNICODE_FRACTIONS}]|\d+\s*[{UNICODE_FRACTIONS}])"
UNITS = (
    r"cups?|c\.|tablespoons?|tbsps?\.?|tbs\.?|tbl\.?|T\.|teaspoons?|tsps?\.?|t\.|ounces?|oz\.?|"
    r"pounds?|lbs?\.?|grams?|g|kilograms?|kg|milliliters?|millilitres?|ml|mL|liters?|litres?|l|"
    r"quarts?|qt\.?|pints?|pt\.?|gallons?|gal\.?|pinch(?:es)?|dash(?:es)?|cloves?|cans?|packages?|"
    r"pkgs?\.?|sticks?|shots?|slices?|pieces?|bunch(?:es)?|sprigs?|heads?|stalks?|handfuls?|"
    r"jars?|bottles?|containers?|envelopes?|sheets?|drops?|splash(?:es)?|scoops?|knobs?"
)
INGREDIENT_LINE = re.compile(
    rf"^\s*(?:[-*•▢☐□◻]\s*)?(?:{QTY}|a |an |one |two |three |pinch|dash|handful|salt|pepper|"
    rf"zest|juice)",
    re.I,
)
LIST_PREFIX = re.compile(r"^\s*(?:[-*•▢☐□◻]+|\(?\d{1,2}[.)]|step\s*\d+[:.)]?)\s+", re.I)

DESCRIPTORS = set(
    """
    a an the of or and to for with into in on at about approx approximately plus more
    large small medium extra jumbo whole half fresh freshly brewed very strong good quality
    unsalted salted softened melted cold warm hot room temperature chilled frozen thawed
    chopped diced minced sliced grated shredded crushed ground packed sifted divided
    finely roughly coarsely thinly thick thin lightly firmly heaping level scant optional
    taste needed garnish serving such as like store bought homemade organic raw cooked
    peeled seeded pitted trimmed rinsed drained beaten lukewarm boiling cubed
    all purpose all-purpose dark light pure real natural regular plain
    """.split()
)

PREP_SENTENCE = re.compile(
    r"^(?:first,?\s+)?(?:pre-?heat|heat the oven|heat oven|set (?:the )?oven|position (?:a )?rack|"
    r"adjust (?:the )?(?:oven )?rack|place (?:a |the )?rack|grease|lightly grease|spray|line|"
    r"butter and flour|flour and butter|prepare (?:a |the |your )?(?:pan|dish|baking))",
    re.I,
)
NEW_BOWL = re.compile(
    r"\b(?:separate|another|second|clean|different)\s+(?:\w+\s+)?(?:bowl|saucepan|pan|pot|skillet|dish)\b|"
    r"^in a (?:\w+[- ]?\w*\s+)?(?:bowl|saucepan|pot|skillet)\b",
    re.I,
)
# Refers to an existing mixture without naming its ingredients.
MIXTURE_REF = re.compile(
    r"\b(?:batter|dough|mixtures?|both|wet (?:and|into|with|to) (?:the )?dry|"
    r"dry (?:and|into|with|to) (?:the )?wet|wet ingredients|dry ingredients)\b",
    re.I,
)
# Adds things to whatever is already in the bowl.
ADDITIVE = re.compile(
    r"\b(?:add|adding|added|(?:stir|beat|mix|fold|whisk|blend|knead|toss|work|pour|sprinkle)\s+in|"
    r"into|onto|to the|over the|mixture|batter|dough|along with|combine with|incorporate|"
    r"return|then)\b",
    re.I,
)
# Something a cook does; sentences with no ingredient and none of these are noise.
COOKING = re.compile(
    r"\b(?:bake|baking|cook|cool|chill|refrigerate|freeze|serve|let|rest|simmer|boil|stir|mix|"
    r"whisk|beat|fold|pour|transfer|spread|cut|slice|top|sprinkle|garnish|roll|knead|shape|"
    r"drop|place|remove|heat|fry|saut[eé]|roast|grill|broil|blend|pur[eé]e|cover|divide|"
    r"scoop|spoon|store|reduce|drain|season|toss|press|flip|turn|wrap|rise|proof|whip|"
    r"combine|until|minutes?|hours?|°|degrees)\b|\d+\s*(?:min|hr|h)\b",
    re.I,
)
REMAINING = re.compile(r"\b(?:remaining|rest of the|all (?:of )?the) ingredients\b", re.I)
# A web page's image caption: starts lowercase, no closing punctuation.
CAPTION = re.compile(r"^[a-z][^.!?:;]*$")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])|;\s+|,?\s+(?:and\s+)?then\s+(?=[a-z])|\n+")


def _norm(word: str) -> str:
    w = word.lower().strip(".,;:!?()[]'\"’")
    if w.endswith("'s") or w.endswith("’s"):
        w = w[:-2]
    for suf, rep in (("ies", "y"), ("oes", "o"), ("ches", "ch"), ("shes", "sh"), ("es", "e"), ("s", "")):
        if len(w) > 3 and w.endswith(suf) and not w.endswith("ss"):
            return w[: -len(suf)] + rep
    return w


# Unit words, normalized the same way as ingredient tokens ("cups" -> "cup").
UNIT_WORDS = {_norm(w) for w in re.sub(r"\(\?:|[\\.?()|:]", " ", UNITS).split()}


def _tokens(text: str) -> list[str]:
    return [_norm(t) for t in re.findall(r"[A-Za-z][A-Za-z'’\-]*", text)]


# --- ingredients ------------------------------------------------------------


@dataclass
class _Ingredient:
    text: str
    keys: list[str]  # significant normalized tokens, in order
    node: Node = field(init=False)

    def __post_init__(self) -> None:
        self.node = Node(self.text)


def ingredient_name(text: str) -> str:
    """Strip quantities, units, parentheticals and trailing prep notes."""
    s = re.sub(r"\([^)]*\)", " ", text)
    s = s.split(",")[0]
    s = re.sub(rf"^\s*(?:{QTY}\s*(?:[-–]|to)?\s*)+", " ", s)
    s = re.sub(rf"^\s*(?:{UNITS})\b\.?", " ", s, flags=re.I)
    s = re.sub(rf"^\s*(?:{QTY}\s*)+", " ", s)
    s = re.sub(rf"^\s*(?:{UNITS})\b\.?", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def _ingredient_keys(text: str) -> list[str]:
    name = ingredient_name(text) or text
    keys: list[str] = []
    for part in re.split(r"\s+", name):
        for sub in re.split(r"-", part) if "-" in part and part.lower() != "all-purpose" else [part]:
            t = _norm(sub)
            if t and t not in DESCRIPTORS and t not in UNIT_WORDS and len(t) > 1 and t.isalpha():
                keys.append(t)
    return keys


# --- section splitting -----------------------------------------------------


def _clean_line(line: str) -> str:
    line = line.replace(" ", " ").strip()
    line = LIST_PREFIX.sub("", line)
    return line.strip()


def _looks_like_ingredient(line: str) -> bool:
    if INGREDIENT_LINE.match(line) and len(line) < 120:
        return True
    return False


def split_sections(text: str) -> tuple[str, list[str], list[str]]:
    raw_lines = [ln for ln in text.splitlines()]
    title = ""
    ingredients: list[str] = []
    steps: list[str] = []
    mode = "pre"
    pre: list[str] = []

    for raw in raw_lines:
        stripped = raw.strip()
        if not stripped:
            continue
        header = stripped.rstrip(":").strip()
        is_header = len(header.split()) <= 4  # not "ingredients laid out on a counter"
        if is_header and ING_HEADERS.match(header):
            mode = "ing"
            continue
        if is_header and STEP_HEADERS.match(header):
            mode = "steps"
            continue
        if SECTION_END.match(stripped):
            mode = "skip"
            continue
        if META.match(stripped):
            continue
        if mode == "pre":
            pre.append(stripped)
        elif mode == "ing":
            line = _clean_line(stripped)
            if line.endswith(":") or (len(line) < 40 and line.lower().startswith("for the")):
                continue  # sub-heading like "For the frosting:"
            ingredients.append(line)
        elif mode == "steps":
            line = _clean_line(stripped)
            if CAPTION.match(line):
                continue  # photo caption copied from the web page
            if re.fullmatch(r"\d+[.:)]?", line):  # a bare step number on its own line
                continue
            steps.append(line)

    if not ingredients and not steps:
        # No headers: classify every line by its shape.
        for line in pre:
            cl = _clean_line(line)
            if _looks_like_ingredient(cl):
                ingredients.append(cl)
            elif ingredients and (len(cl) > 40 or cl.endswith(".")):
                steps.append(cl)
            elif not title and not ingredients:
                title = cl
        return title, ingredients, steps

    if not ingredients:
        # Instructions header but no ingredients header: the ingredient list is
        # in the lines before the instructions.
        cleaned = [_clean_line(line) for line in pre]
        ingredients = [c for c in cleaned if _looks_like_ingredient(c)]
        pre = [c for c in cleaned if not _looks_like_ingredient(c)]

    # Title: the first short line before the ingredients that isn't a sentence.
    for line in pre:
        if len(line) <= 80 and not line.endswith((".", "!", "?")):
            title = line
            break
    else:
        if pre:
            title = pre[0][:80]
    if mode == "ing" and not steps:
        # Instructions header missing: trailing sentences in the ingredient list.
        keep: list[str] = []
        for ln in ingredients:
            (steps if (not _looks_like_ingredient(ln) and len(ln) > 40) else keep).append(ln)
        ingredients = keep
    return title, ingredients, steps


def split_sentences(steps: list[str]) -> list[str]:
    out: list[str] = []
    for para in steps:
        # Don't split on abbreviations like "tsp." or "approx."
        protected = re.sub(r"\b(tsp|tbsp|tbs|oz|lb|lbs|approx|min|hr|qt|pt|pkg|no|e\.g|i\.e)\.", r"\1<DOT>", para, flags=re.I)
        for s in SENTENCE_SPLIT.split(protected):
            s = s.replace("<DOT>", ".").strip()
            if len(re.sub(r"\W", "", s)) >= 2:
                out.append(s)
    return out


# --- matching ---------------------------------------------------------------


def _mention_pos(sentence: str, ing: _Ingredient) -> int:
    """Token index where the sentence first names this ingredient."""
    toks = _tokens(sentence)
    n = len(ing.keys)
    for i in range(len(toks) - n + 1):
        if toks[i : i + n] == ing.keys:
            return i
    hits = [i for i, t in enumerate(toks) if t in ing.keys]
    return min(hits) if hits else len(toks)


def _phrase_hit(toks: list[str], keys: list[str]) -> list[str] | None:
    """Longest multi-word tail of the name that the sentence contains verbatim.

    "wide egg noodles" is named in "boil the egg noodles" by its tail "egg noodles".
    """
    for start in range(len(keys) - 1):
        tail = keys[start:]
        n = len(tail)
        if any(toks[i : i + n] == tail for i in range(len(toks) - n + 1)):
            return tail
    return None


def _match(sentence: str, ings: list[_Ingredient]) -> list[_Ingredient]:
    toks = _tokens(sentence)
    tokset = set(toks)
    # A key is distinctive if it belongs to exactly one ingredient.
    owners: dict[str, list[_Ingredient]] = {}
    for ing in ings:
        for k in set(ing.keys):
            owners.setdefault(k, []).append(ing)

    matched: list[_Ingredient] = []
    phrases: dict[int, list[str]] = {}  # id(ingredient) -> multi-word name it matched by
    for ing in ings:
        if not ing.keys:
            continue
        phrase = _phrase_hit(toks, ing.keys)
        if phrase:  # a multi-word name is the strongest match
            phrases[id(ing)] = phrase
            matched.append(ing)
            continue
        hits = [k for k in ing.keys if k in tokset]
        if hits and (any(len(owners[k]) == 1 for k in hits) or ing.keys[-1] in hits):
            matched.append(ing)

    # When a word ("sugar", "egg") matched one ingredient only because it is part
    # of another's multi-word name ("brown sugar", "egg noodles"), drop it.
    if phrases:
        phrase_words = {k for p in phrases.values() for k in p}
        matched = [
            i for i in matched
            if id(i) in phrases or not {k for k in i.keys if k in tokset} <= phrase_words
        ]
    return matched


ARTICLES = {"the", "a", "an", "some", "your", "all"}
CONNECTORS = {"and", "or", "&", "plus", "with", "along"}
TRAILING_JUNK = ARTICLES | CONNECTORS | {"of"}


def _strip_names(sentence: str, used: list[_Ingredient]) -> str:
    """Make a short step label: drop ingredient words and the filler around them."""
    names: set[str] = set()
    for ing in used:
        names.update(ing.keys)
        names.update(_norm(w) for w in ingredient_name(ing.text).split())
    names.discard("")

    s = re.sub(
        r"^(?:in an? |in the )(?:[\w-]+ ){0,3}?(?:bowl|saucepan|pan|pot|skillet|dish),?\s*",
        "", sentence, flags=re.I,
    )
    s = re.sub(r"^(?:then|next|now|finally|first|meanwhile),?\s+", "", s, flags=re.I)
    words = s.split()
    gone = [_norm(w) in names for w in words]

    def bare(i: int) -> str:
        return words[i].lower().strip(",;.")

    # Articles directly before a removed word go too ("the butter").
    for i in range(len(words) - 1):
        if bare(i) in ARTICLES and gone[i + 1]:
            gone[i] = True
    # Connectors between removed words go ("butter, sugar, and eggs").
    for i, _ in enumerate(words):
        if bare(i) in CONNECTORS and not gone[i]:
            prev = next((gone[j] for j in range(i - 1, -1, -1) if bare(j) not in CONNECTORS), False)
            nxt = next((gone[j] for j in range(i + 1, len(words)) if bare(j) not in CONNECTORS), True)
            if prev and nxt:
                gone[i] = True
    kept = [w for w, g in zip(words, gone) if not g]
    while kept and kept[-1].lower().strip(",;.") in TRAILING_JUNK:
        kept.pop()
    out = " ".join(kept).strip(" ,;").rstrip(".").strip(" ,")
    out = re.sub(r"\s+,", ",", out)
    return out[:1].lower() + out[1:]


# --- tree building -------------------------------------------------------


def parse_text(text: str) -> Recipe:
    title, ing_lines, step_lines = split_sections(text)
    ings = [_Ingredient(t, _ingredient_keys(t)) for t in ing_lines]
    recipe = Recipe(title=title)

    owner: dict[int, Node] = {}  # id(node) -> the step that consumed it
    open_groups: list[Node] = []  # top-level nodes built so far, in creation order
    current: Node | None = None

    def top_of(node: Node) -> Node:
        while id(node) in owner:
            node = owner[id(node)]
        return node

    for sentence in split_sentences(step_lines):
        if PREP_SENTENCE.match(sentence):
            recipe.notes.append(sentence.rstrip("."))
            continue

        matched = _match(sentence, ings)
        if REMAINING.search(sentence):
            matched += [i for i in ings if id(i.node) not in owner and i not in matched]

        if not matched and not COOKING.search(sentence):
            continue  # chatter, not an instruction

        groups: list[Node] = []
        for ing in matched:
            if id(ing.node) in owner:
                g = top_of(ing.node)
                if g not in groups:
                    groups.append(g)
        # New ingredients go in the order the sentence names them, so rows read
        # like the instructions regardless of how the ingredient list was ordered.
        fresh = [
            i.node
            for i in sorted(matched, key=lambda i: _mention_pos(sentence, i))
            if id(i.node) not in owner
        ]
        step_groups = [g for g in open_groups if not g.is_ingredient]
        if MIXTURE_REF.search(sentence) and len(step_groups) > 1:
            groups += [g for g in step_groups if g not in groups]
        elif current is not None and current not in groups:
            if not matched or (ADDITIVE.search(sentence) and not NEW_BOWL.search(sentence)):
                groups.append(current)
        groups.sort(key=open_groups.index)
        children = groups + fresh

        if not children:
            # Nothing to act on yet and no ingredients: treat as a note.
            recipe.notes.append(sentence.rstrip("."))
            continue

        label = _strip_names(sentence, matched) or "combine"
        step = Node(label, children)
        for ch in children:
            owner[id(ch)] = step
            if ch in open_groups:
                open_groups.remove(ch)
        open_groups.append(step)
        current = step

    leftovers = [i.node for i in ings if id(i.node) not in owner]
    recipe.roots = open_groups + leftovers
    return recipe

