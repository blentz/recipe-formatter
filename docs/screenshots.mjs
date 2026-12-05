// Regenerates the screenshots in docs/images from a throwaway server.
//   PW_CHROMIUM=/usr/bin/chromium-browser node docs/screenshots.mjs
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const PORT = 8765;
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = "docs/images";
const source = readFileSync("docs/sample-recipe.txt", "utf8");

// The parser's guess, with the step labels shortened by hand: the editing the
// guide describes.
const pancakes = `# Buttermilk Pancakes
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
`;
const others = [
  "# Garlic Rice\nsimmer 18 min, covered\n  add\n    sauté 1 min\n      1 Tbsp butter\n      2 cloves garlic, minced\n    1 cup rice\n    2 cups water\n",
  "# Vinaigrette\n> Use a jar with a tight lid\nshake\n  3 Tbsp olive oil\n  1 Tbsp red wine vinegar\n  1 tsp Dijon mustard\n  pinch of salt\n",
];

mkdirSync(OUT, { recursive: true });
const dir = mkdtempSync(join(tmpdir(), "rf-shots-"));
// An Ollama address nothing listens on: the AI button and model menu still
// show, with just the default model, whatever is installed locally.
const server = spawn("uv", ["run", "recipe-formatter", "serve", "--port", String(PORT),
  "--db", join(dir, "shots.db")],
  { stdio: "inherit", env: { ...process.env, RF_OLLAMA_URL: "http://127.0.0.1:9" } });

async function api(method, path, body) {
  const res = await fetch(BASE + path, {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status}`);
  return res.json();
}

try {
  for (let i = 0; ; i++) {
    try { await fetch(`${BASE}/api/config`); break; } catch {
      if (i > 100) throw new Error("server did not start");
      await new Promise((r) => setTimeout(r, 200));
    }
  }
  for (const structure of others) await api("POST", "/api/recipes", { structure });
  const rec = await api("POST", "/api/recipes", { source_text: source, structure: pancakes });

  const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || undefined });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  await page.goto(BASE);
  await page.locator("#recipe-list li", { hasText: "Buttermilk Pancakes" }).click();
  await page.locator("#recipe-list li", { hasText: "Buttermilk Pancakes" }).locator("input").check();
  await page.locator("#recipe-list li", { hasText: "Vinaigrette" }).locator("input").check();
  await page.locator("#preview svg").waitFor();
  await page.screenshot({ path: `${OUT}/app.png`, fullPage: true });

  const card = await fetch(`${BASE}/api/recipes/${rec.id}/card.png?scale=1.5`);
  writeFileSync(`${OUT}/card.png`, Buffer.from(await card.arrayBuffer()));
  await browser.close();
} finally {
  server.kill();
  rmSync(dir, { recursive: true, force: true });
}
