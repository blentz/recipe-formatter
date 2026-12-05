from recipe_formatter import dsl, textparse
from recipe_formatter.textparse import ingredient_name


def structure(text):
    return dsl.dump(textparse.parse_text(text))


def test_reference_brownies(fixture_text):
    r = textparse.parse_text(fixture_text("brownies_pasted.txt"))
    assert r.title == "Espresso Brownies"
    assert r.notes == ["Butter and flour an 8x8-in pan", "Preheat oven to 350°F (170°C)"]
    # same shape as the reference card; meme text dropped
    assert dsl.dump(r).splitlines()[3:] == [
        "bake for 30 to 40 minutes",
        "  fold in",
        "    add and mix well",
        "      mix in",
        "        melt",
        "          4 oz (115 g) unsalted butter",
        "        1 cup (200 g) sugar",
        "        1/4 tsp. (2.5 mL) vanilla extract",
        "      1 shot (4 Tbs; 60 mL) fresh brewed espresso or very strong coffee",
        "      2 large (100 g) eggs",
        "    1/2 cup (80 g) all-purpose flour",
        "    1/3 cup (80 g) Hershey's cocoa powder",
        "    1/4 tsp. (1.3 g) baking soda",
        "    1/4 tsp. (1.5 g) table salt",
    ]


def test_separate_group_merged_by_batter(fixture_text):
    out = structure(fixture_text("cookies_pasted.txt"))
    r = dsl.parse(out)
    assert r.notes == ["Preheat the oven to 350 degrees F (175 degrees C)"]
    # baking soda is dissolved on its own, then added to the batter with the salt
    add = r.roots[0].children[0].children[0].children[0]
    assert add.text == "add to batter"
    assert [c.text for c in add.children] == ["stir in", "dissolve in", "½ teaspoon salt"]
    assert [c.text for c in add.children[1].children] == ["1 teaspoon baking soda", "2 teaspoons hot water"]
    # every ingredient used exactly once
    assert len(r.ingredients()) == 10 and len(r.roots) == 1


def test_separate_bowl_then_combine():
    text = """Muffins
Ingredients
2 cups flour
1 tsp baking powder
1/2 tsp salt
1 cup milk
2 eggs
1/2 cup oil
Instructions
In a large bowl, whisk the flour, baking powder and salt.
In a separate bowl, beat the milk, eggs and oil.
Pour the wet ingredients into the dry ingredients and stir until just combined.
Bake 20 minutes.
"""
    r = textparse.parse_text(text)
    assert len(r.roots) == 1
    bake = r.roots[0]
    assert bake.text == "bake 20 minutes"
    combine = bake.children[0]
    assert [c.text for c in combine.children] == ["whisk", "beat"]
    assert [i.text for i in combine.children[0].children] == ["2 cups flour", "1 tsp baking powder", "1/2 tsp salt"]


def test_full_name_beats_shared_word():
    text = """Ingredients
1 cup brown sugar
1 cup white sugar
1 egg
Instructions
Beat the egg with the brown sugar.
Stir in the white sugar.
"""
    r = textparse.parse_text(text)
    beat = r.roots[0].children[0]
    assert [c.text for c in beat.children] == ["1 egg", "1 cup brown sugar"]  # mention order
    assert [c.text for c in r.roots[0].children[1:]] == ["1 cup white sugar"]


def test_no_headers():
    text = """Simple Toast
1 slice bread
1 tbsp butter
Toast the bread until golden.
Spread the butter over the toast.
"""
    r = textparse.parse_text(text)
    assert r.title == "Simple Toast"
    assert len(r.ingredients()) == 2 and len(r.roots) == 1


def test_unmentioned_ingredients_kept():
    r = textparse.parse_text("Ingredients\n1 cup rice\n2 cups water\nfresh parsley\nInstructions\nBoil the water.\n")
    assert {i.text for i in r.ingredients()} == {"1 cup rice", "2 cups water", "fresh parsley"}


def test_ingredient_name():
    assert ingredient_name("1 1/2 cups (200 g) all-purpose flour, sifted") == "all-purpose flour"
    assert ingredient_name("½ tsp. salt") == "salt"
    assert ingredient_name("2 large eggs") == "large eggs"


def test_sentence_split_keeps_abbreviations():
    assert textparse.split_sentences(["Add 1 tsp. salt and stir. Bake."]) == ["Add 1 tsp. salt and stir.", "Bake."]


def _shuffled_ingredients(src, seed):
    import random
    import re

    lines = src.splitlines()
    i0 = next(i for i, l in enumerate(lines) if l.strip().lower().startswith("ingredients")) + 1
    i1 = next(i for i in range(i0, len(lines))
              if not lines[i].strip() or re.match(r"\s*(instructions|directions)", lines[i], re.I))
    ing = lines[i0:i1]
    random.Random(seed).shuffle(ing)
    return "\n".join(lines[:i0] + ing + lines[i1:])


import pytest  # noqa: E402


@pytest.mark.parametrize("name", ["brownies_pasted.txt", "cookies_pasted.txt"])
def test_ingredient_list_order_does_not_matter(fixture_text, name):
    """Rows follow the steps, not the pasted list: any shuffle gives the same card."""
    src = fixture_text(name)
    base = structure(src)
    for seed in range(50):
        assert structure(_shuffled_ingredients(src, seed)) == base, f"seed {seed}"


def test_rows_regrouped_by_step():
    """Ingredients listed out of use order are regrouped so each step's rows are adjacent."""
    text = """Ingredients
1/2 tsp salt
2 eggs
1 cup flour
1 cup milk
1 tbsp butter
Instructions
Whisk the eggs and milk.
Whisk in the flour and salt.
Melt the butter in a pan.
Pour in the batter and cook 2 minutes.
"""
    from recipe_formatter.layout import layout

    r = textparse.parse_text(text)
    rows = [c.text for c in sorted((c for c in layout(r).cells if c.kind == "ingredient"),
                                   key=lambda c: c.row0)]
    assert rows == ["2 eggs", "1 cup milk", "1 cup flour", "1/2 tsp salt", "1 tbsp butter"]
    cook = r.roots[0]
    assert [c.text for c in cook.children] == ["whisk in", "melt in a pan"]


# --- section splitting ------------------------------------------------------

def test_sections_skip_notes_subheadings_and_step_numbers():
    title, ings, steps = textparse.split_sections("""Pancakes
Serves 4
Ingredients
For the batter:
1 cup flour
Instructions
1.
Whisk the flour.
Notes
These freeze well.
""")
    assert title == "Pancakes"
    assert ings == ["1 cup flour"]
    assert steps == ["Whisk the flour."]


def test_title_falls_back_to_first_sentence_or_nothing():
    assert textparse.split_sections("My grandma made this.\nIngredients\n1 egg\n")[0] == "My grandma made this."
    assert textparse.split_sections("Ingredients\n1 egg\n")[0] == ""


def test_missing_instructions_header():
    _, ings, steps = textparse.split_sections(
        "Ingredients\n1 egg\n1 cup milk\nWhisk the egg and milk together until smooth and frothy.\n")
    assert ings == ["1 egg", "1 cup milk"]
    assert steps == ["Whisk the egg and milk together until smooth and frothy."]


def test_no_headers_classifies_lines():
    title, ings, steps = textparse.split_sections(
        "Toast\n1 slice bread\nGarnish\nToast the bread until golden brown and crisp.\n")
    assert title == "Toast" and ings == ["1 slice bread"]
    # short non-sentence after ingredients is neither title nor step
    assert steps == ["Toast the bread until golden brown and crisp."]


def test_sentence_fragments_dropped():
    assert textparse.split_sentences(["Stir. A. Done!"]) == ["Stir.", "Done!"]


# --- matching ----------------------------------------------------------------

def test_ingredient_without_name_never_matches():
    r = textparse.parse_text("Ingredients\n2 cups\n1 egg\nInstructions\nBeat the egg.\n")
    assert [c.text for c in r.roots[0].children] == ["1 egg"]
    assert r.roots[1].text == "2 cups"


def test_shared_non_head_word_is_not_a_match():
    r = textparse.parse_text("Ingredients\n1 tsp baking soda\n1 tsp baking powder\n"
                             "Instructions\nPreheat for baking.\nStir the baking soda.\n")
    assert [c.text for c in r.roots[0].children] == ["1 tsp baking soda"]


# --- tree building ---------------------------------------------------------

def test_mentioning_used_ingredients_pulls_in_their_bowls():
    r = textparse.parse_text("""Ingredients
2 eggs
1 cup milk
1 cup flour
1 pinch salt
Instructions
Whisk the eggs and milk.
In a separate bowl, mix the flour and salt.
Add the eggs and milk to the flour and stir.
""")
    assert len(r.roots) == 1
    assert [c.text for c in r.roots[0].children] == ["whisk", "mix"]


def test_remaining_ingredients():
    r = textparse.parse_text("Ingredients\n1 cup oats\n1 cup milk\n1 tbsp honey\n"
                             "Instructions\nSoak the oats in the milk.\nStir in the remaining ingredients.\n")
    assert [c.text for c in r.roots[0].children] == ["soak in", "1 tbsp honey"]


def test_opening_action_without_ingredients_is_a_note():
    r = textparse.parse_text("Ingredients\n1 cup rice\nInstructions\nBring a pot of water to a boil.\nCook the rice.\n")
    assert r.notes == ["Bring a pot of water to a boil"]
    assert r.roots[0].text == "cook"
