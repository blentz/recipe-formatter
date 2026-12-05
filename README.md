# Recipe Formatter

Paste a recipe from anywhere and get a tabular "box" recipe card, in the style of
`reference.jpg`: ingredients run down the left, and each step is a cell spanning
every ingredient it combines, so the whole recipe reads as one diagram.

Recipes are stored in SQLite with full create/read/update/delete. Cards export as
SVG, PNG, JPG or PDF, and several cards can be printed per page.

## Run

```sh
uv sync
uv run recipe-formatter serve            # http://127.0.0.1:8000
```

1. Paste the recipe text and click **Format**. Blog chatter, meme captions, and
   "Prep time"/"Serves" lines are ignored.
2. Check the card structure on the left. The preview updates as you type.
3. **Save**, then download the card, or tick recipes in the list and print them
   1, 2, 3, 4, 6 or 8 per page (Letter or A4, portrait or landscape, with optional
   cut guides). **Print…** opens a print-ready page; **PDF** downloads the sheets.

## Card structure format

The parser makes a best guess, so you can fix the result by editing this text:

```
# Espresso Brownies
> Butter and flour an 8x8-in pan
> Preheat oven to 350°F (170°C)
bake 350°F (170°C) 30 to 40 min
  fold in
    mix
      melt
        4 oz (115 g) unsalted butter
      1 cup (200 g) sugar
    1/2 cup (80 g) all-purpose flour
```

- `# ...` is the title, and each `> ...` is a full-width note above the table.
- Indent a line under a step to make it one of that step's inputs. A line with
  nothing under it is an ingredient.
- The last step is the outermost line, and earlier steps nest inside it.

## Parsing

- **Format** uses a built-in heuristic parser (`textparse.py`). It finds the
  ingredient and instruction sections, matches ingredient names inside each
  instruction sentence, follows the "current bowl" through the recipe, and
  notices "in a separate bowl" and references to "the batter" or "the mixtures".
- **Format with AI** (optional) asks an Ollama model to write the structure. If
  the output doesn't parse, or it repeats, drops or invents ingredients, the app
  falls back to the heuristic parser and shows a warning.

## Configuration (environment variables)

| Variable | Default | |
|---|---|---|
| `RF_DB` | `recipes.db` | SQLite file (`serve --db` overrides) |
| `RF_OLLAMA_URL` | `http://192.168.50.64:11434` | set to an empty string to hide the AI button |
| `RF_OLLAMA_MODEL` | `gpt-oss:20b` | |
| `RF_OLLAMA_TIMEOUT` | `120` | seconds |

## CLI

```sh
uv run recipe-formatter parse recipe.txt               # print the guessed structure
uv run recipe-formatter render recipe.txt -o card.png  # pasted text -> svg/png/jpg/pdf
uv run recipe-formatter render card.txt --structure -o card.pdf
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/recipes?q=` | list or search recipes |
| POST | `/api/recipes` | create from `{source_text, structure}`; leave `structure` empty to auto-parse |
| GET/PUT/DELETE | `/api/recipes/{id}` | read, update or delete a recipe |
| POST | `/api/parse` | `{text, method: "heuristic" or "llm"}` returns `{structure}` |
| POST | `/api/preview` | `{structure}` returns an SVG |
| GET | `/api/recipes/{id}/card.{svg,png,jpg,pdf}` | export one card (`?scale=` for raster) |
| GET | `/api/sheet.{pdf,svg,png,jpg}?ids=1,2&per_page=4&paper=letter&landscape=false` | multi-card sheets (`&page=N` for image formats) |
| GET | `/print?ids=...` | print-ready HTML |

## Development

Every layer must keep 100% coverage (lines and branches). Builds fail below that.

```sh
uv run pytest        # Python: tests/unit + tests/behavior (API and CLI workflows)
npm install
npm test             # front end unit tests (Vitest + jsdom), 100% coverage gate on app.js
npm run test:e2e     # behavioral tests: a real browser drives the real server (Playwright)
npm run test:all     # all three
```

Playwright uses its own Chromium (`npx playwright install chromium`), or set
`PW_CHROMIUM=/usr/bin/chromium-browser` to use the system one.

Text is measured with built-in Helvetica metrics, so layout needs no font files.
Rendering uses Liberation Sans or Arial, which have the same metrics. The PNG,
JPG and PDF exports use CairoSVG, which needs the system `cairo` library.
