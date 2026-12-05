# Recipe Formatter user guide

Recipe Formatter turns a recipe copied from a website, an email or a social
media post into a compact "box" recipe card. Ingredients run down the left side,
and each step is a cell spanning every ingredient it combines, so you can follow
the whole recipe at a glance.

![The Recipe Formatter window](images/app.png)

This guide covers using the app in a browser. To install or run it, see the
[README](../README.md).

## Contents

- [The window](#the-window)
- [Make a card](#make-a-card)
- [Fix the structure](#fix-the-structure)
- [Format with AI](#format-with-ai)
- [Save, find and delete recipes](#save-find-and-delete-recipes)
- [Download a card](#download-a-card)
- [Print several cards per page](#print-several-cards-per-page)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Troubleshooting](#troubleshooting)

## The window

- **Left side:** your saved recipes, a search box, and the **Print selected
  cards** box.
- **1. Paste recipe text:** where the original recipe goes.
- **2. Check the card structure:** an editable outline of the card, with a live
  preview beside it.
- **Bottom:** **Save**, **Delete**, and the download buttons.

## Make a card

1. Click **+ New recipe**.
2. Paste the whole recipe into **1. Paste recipe text**. You don't need to tidy
   it first: stories, comments, "Prep time" and "Servings" lines, and other
   chatter are ignored. The parser needs a list of ingredients and the
   instructions; headings such as "Ingredients" and "Instructions" help but
   aren't required.
3. Click **Format**. The outline appears in **2. Check the card structure**,
   and the card appears in **Preview**.
4. Check the preview. If a step is in the wrong place or a label is too long,
   edit the outline (see [Fix the structure](#fix-the-structure)). The preview
   updates as you type.
5. Click **Save**.

Try it with [sample-recipe.txt](sample-recipe.txt). Formatting it gives the
structure below. The labels in the screenshot were then shortened by hand.

```
# Buttermilk Pancakes
> Heat a griddle over medium heat and lightly grease it
cook 1/4 cup portions for 2 to 3 minutes per side, until golden
  stir the wet ingredients into the dry ingredients until just combined
    whisk
      2 cups (250 g) all-purpose flour
      ...
    beat and melted
      2 cups (480 mL) buttermilk
      ...
```

If you click **Format** again on a saved recipe, the app asks before replacing
the structure you saved.

## Fix the structure

The outline is plain text that describes the card:

![The finished pancake card](images/card.png)

```
# Buttermilk Pancakes
> Heat a griddle over medium heat and lightly grease it
cook 2 to 3 min per side
  stir until just combined
    whisk
      2 cups (250 g) all-purpose flour
      2 Tbsp (25 g) sugar
      2 tsp baking powder
      1/2 tsp baking soda
      1/2 tsp salt
    beat
      2 cups (480 mL) buttermilk
      2 large eggs
      3 Tbsp (45 g) butter, melted
```

| Line | Meaning |
|---|---|
| `# Buttermilk Pancakes` | The card's title. |
| `> Heat a griddle…` | A note printed across the full width of the card, above the table. Use these for preheating, greasing pans and other preparation. Add as many as you need. |
| A line with lines indented under it | A step, such as `whisk`. The indented lines are what goes into it. |
| A line with nothing indented under it | An ingredient. |
| A blank line, or one starting with `//` | Ignored. Use `//` for comments to yourself. |

Read the outline from the outside in: the last thing you do (`cook…`) is the
outermost line, and the earliest steps are indented deepest.

Some common fixes:

- **Shorten a label.** Step labels share a narrow column, so "stir until just
  combined" reads better than a whole sentence from the original recipe.
- **Continue in the same bowl.** When a step keeps working on the same
  mixture, indent the earlier step under it, followed by the new ingredients:

  ```
  mix
    melt
      4 oz butter
    1 cup sugar
  ```

- **Combine separate bowls.** Put each bowl's step side by side under the step
  that combines them, as `whisk` and `beat` sit under `stir until just
  combined` above.
- **Move an ingredient.** Cut the line and paste it under a different step,
  at that step's indentation plus two spaces.

Indent with spaces; pressing **Tab** in the outline inserts two. Each line must
line up with one of the lines above it. If it doesn't, the preview shows an
error with the line number.

## Format with AI

If the app is connected to an [Ollama](https://ollama.com) server, a **Format
with AI** button appears next to **Format**, with a menu of the models installed
on that server. The AI is often better than the built-in parser at recipes with
unusual wording or several bowls.

1. Choose a model from the menu. The app remembers your choice in this
   browser.
2. Click **Format with AI**. The status line shows which model is working. It
   can take a minute, longer if the model has to load first.

The app checks the AI's answer. If it can't be read, or it repeats, leaves out
or invents ingredients, the app uses the built-in parser instead and says why
in red. Check the preview either way.

If the button isn't there, AI formatting is turned off on this server.

## Save, find and delete recipes

- **Save** stores the pasted text and the outline together. "Unsaved changes"
  appears beside the button until you do.
- Click a recipe in the list to open it. If you have unsaved changes, the app
  asks before discarding them. It also warns you before you close the tab.
- Type in **Search recipes…** to filter the list by title.
- **Delete** removes the open recipe after you confirm. This can't be undone.

## Download a card

Click **SVG**, **PNG**, **JPG** or **PDF** next to **Download**. Unsaved changes
are saved first.

- **PNG** or **JPG** for sharing or sending in a message.
- **PDF** for printing a single card.
- **SVG** for editing in a drawing program, or for scaling to any size.

## Print several cards per page

1. Tick the box beside each recipe you want in the list, or use **Select all**.
   The count appears at the bottom of the print box.
2. Choose **Cards per page** (1, 2, 3, 4, 6 or 8), the **Paper** size (Letter or
   A4), and whether to use **Landscape**.
3. Leave **Cut guides** on to print dashed lines between cards.
4. Click **Print…** to open the pages in a new tab with your browser's print
   dialog, or **PDF** to download them.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+S (⌘S on a Mac) | Save |
| Tab, in the outline | Insert two spaces |

## Troubleshooting

**An ingredient is missing or attached to the wrong step.** Move its line in
the outline. The built-in parser matches ingredient names inside each
instruction, so an instruction that says "add the dry ingredients" instead of
naming them can confuse it. **Format with AI** usually handles these.

**The preview shows "indentation does not match any enclosing level".** A line
is indented to a depth that none of the lines above it use. Line it up with its
siblings.

**"AI unavailable, used the built-in parser…"** The AI didn't produce a usable
card. The message gives the reason: the server may be unreachable, the model
may have timed out while loading, or its answer left out ingredients. Try again,
or pick a different model.

**Nothing happens when I click Print….** Your browser may have blocked the new
tab. Allow pop-ups for the app, or use **PDF** instead.
