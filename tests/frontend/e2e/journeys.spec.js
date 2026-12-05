// Behavioral tests: a real browser driving the real app and database.
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const fixture = (name) => readFileSync(`tests/fixtures/${name}`, "utf8");
const BROWNIES = fixture("brownies_pasted.txt");
const COOKIES = fixture("cookies_pasted.txt");

test.beforeEach(async ({ request, page }) => {
  for (const r of await (await request.get("/api/recipes")).json()) {
    await request.delete(`/api/recipes/${r.id}`);
  }
  await page.goto("/");
});

async function pasteAndSave(page, text) {
  await page.locator("#source").fill(text);
  await page.getByRole("button", { name: "Format", exact: true }).click();
  await expect(page.locator("#parse-status")).toHaveText("Done. Check the structure, then save.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("#save-status")).toHaveText("Saved");
}

test("paste a recipe, see the tabular card, save it, and find it after a reload", async ({ page }) => {
  await expect(page.locator("#recipe-list")).toHaveText("No recipes yet. Paste one to start.");
  await page.locator("#source").fill(BROWNIES);
  await page.getByRole("button", { name: "Format", exact: true }).click();

  const structure = page.locator("#structure");
  await expect(structure).toHaveValue(/^# Espresso Brownies\n/);
  await expect(structure).not.toHaveValue(/readable/); // meme text dropped
  const card = page.locator("#preview svg");
  for (const word of ["Espresso Brownies", "Preheat oven to 350°F (170°C)", "melt", "4 oz (115 g) unsalted butter"]) {
    await expect(card.getByText(word, { exact: true })).toBeVisible();
  }
  // Ingredients are ordered by the steps that use them: butter first, salt last.
  const rows = await card.locator("text[text-anchor=start]").allTextContents();
  expect(rows[0]).toBe("4 oz (115 g) unsalted butter");
  expect(rows.at(-1)).toBe("1/4 tsp. (1.5 g) table salt");
  await expect(page.locator("#save-status")).toHaveText("Unsaved changes");

  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("#recipe-list li")).toHaveText(["Espresso Brownies"]);

  await page.reload();
  await page.locator("#recipe-list li", { hasText: "Espresso Brownies" }).click();
  await expect(structure).toHaveValue(/fold in/);
  await expect(page.locator("#source")).toHaveValue(BROWNIES);
  await expect(page.locator("#delete-btn")).toBeEnabled();
});

test("edit the structure: live preview, Tab indents, errors explained, title change saved", async ({ page }) => {
  await pasteAndSave(page, BROWNIES);
  const structure = page.locator("#structure");

  await structure.fill("# Quick Mix\nwhisk\nmilk");
  await structure.press("Control+End");
  await structure.press("Home");
  await structure.press("Tab");
  await expect(structure).toHaveValue("# Quick Mix\nwhisk\n  milk");
  await expect(page.locator("#preview svg").getByText("whisk", { exact: true })).toBeVisible();

  await structure.fill("a\n    b\n  c");
  await expect(page.locator("#preview-error")).toContainText("line 3");
  await structure.fill("# Brownies Deluxe\nmix\n  cocoa\n");
  await expect(page.locator("#preview-error")).toHaveText("");

  await structure.press("Control+s");
  await expect(page.locator("#recipe-list li")).toHaveText(["Brownies Deluxe"]);
});

for (const [fmt, magic] of [["svg", "<svg"], ["png", "\x89PNG"], ["jpg", "\xff\xd8"], ["pdf", "%PDF"]]) {
  test(`download the card as ${fmt.toUpperCase()}`, async ({ page }) => {
    await pasteAndSave(page, BROWNIES);
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.locator(`.export[data-fmt="${fmt}"]`).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`espresso-brownies.${fmt}`);
    const bytes = readFileSync(await download.path());
    expect(bytes.subarray(0, magic.length).toString("latin1")).toBe(magic);
  });
}

test("exporting unsaved work saves it first", async ({ page }) => {
  await page.locator("#source").fill(COOKIES);
  await page.getByRole("button", { name: "Format", exact: true }).click();
  await expect(page.locator("#structure")).toHaveValue(/Chocolate Chip/);
  const [download] = await Promise.all([page.waitForEvent("download"), page.locator('.export[data-fmt="png"]').click()]);
  expect(download.suggestedFilename()).toBe("the-best-chocolate-chip-cookies.png");
  await expect(page.locator("#recipe-list li")).toHaveText(["The Best Chocolate Chip Cookies"]);
});

test("print several cards per page", async ({ page }) => {
  await pasteAndSave(page, BROWNIES);
  await page.getByRole("button", { name: "+ New recipe" }).click();
  await pasteAndSave(page, COOKIES);
  await expect(page.getByRole("button", { name: "Print…" })).toBeDisabled();

  await page.locator("#select-all").check();
  await expect(page.locator("#print-hint")).toHaveText("2 cards selected.");
  await page.locator("#per-page").selectOption("2");
  await page.locator("#paper").selectOption("a4");

  const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF" }).first().click()]);
  expect(pdf.suggestedFilename()).toBe("recipe-cards.pdf");
  const text = readFileSync(await pdf.path(), "latin1");
  expect(text.startsWith("%PDF")).toBe(true);
  expect(text.match(/\/Type\s*\/Page[^s]/g)).toHaveLength(1); // both cards on one page

  const [popup] = await Promise.all([page.waitForEvent("popup"), page.getByRole("button", { name: "Print…" }).click()]);
  await popup.waitForLoadState();
  expect(popup.url()).toContain("per_page=2");
  expect(popup.url()).toContain("paper=a4");
  await expect(popup.locator(".page")).toHaveCount(1);
  await expect(popup.locator(".page svg > g")).toHaveCount(2);
});

test("search the list", async ({ page }) => {
  await pasteAndSave(page, BROWNIES);
  await page.getByRole("button", { name: "+ New recipe" }).click();
  await pasteAndSave(page, COOKIES);
  await page.locator("#search").fill("cookie");
  await expect(page.locator("#recipe-list li")).toHaveText(["The Best Chocolate Chip Cookies"]);
  await page.locator("#search").fill("nope");
  await expect(page.locator("#recipe-list li")).toHaveText(["No matches."]);
});

test("delete asks for confirmation", async ({ page }) => {
  await pasteAndSave(page, BROWNIES);
  page.once("dialog", (d) => d.dismiss());
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.locator("#recipe-list li")).toHaveText(["Espresso Brownies"]);

  page.once("dialog", (d) => {
    expect(d.message()).toBe('Delete "Espresso Brownies"? This cannot be undone.');
    d.accept();
  });
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.locator("#recipe-list li")).toHaveText(["No recipes yet. Paste one to start."]);
  await expect(page.locator("#structure")).toHaveValue("");
});

test("switching recipes with unsaved edits asks first", async ({ page }) => {
  await pasteAndSave(page, BROWNIES);
  await page.getByRole("button", { name: "+ New recipe" }).click();
  await pasteAndSave(page, COOKIES);
  await page.locator("#structure").fill("# Changed\nx\n");

  page.once("dialog", (d) => d.dismiss());
  await page.locator("#recipe-list li", { hasText: "Espresso Brownies" }).click();
  await expect(page.locator("#structure")).toHaveValue("# Changed\nx\n");

  page.once("dialog", (d) => d.accept());
  await page.locator("#recipe-list li", { hasText: "Espresso Brownies" }).click();
  await expect(page.locator("#structure")).toHaveValue(/^# Espresso Brownies/);
});

test("AI formatting falls back to the built-in parser when the model is unreachable", async ({ page }) => {
  const ai = page.getByRole("button", { name: "Format with AI" });
  await expect(ai).toBeVisible();
  await page.locator("#source").fill(COOKIES);
  await ai.click();
  // The test server's Ollama is unreachable, so the menu offers just the default model.
  await expect(page.getByLabel("AI model")).toHaveValue("gpt-oss:20b");
  await expect(page.locator("#parse-status")).toHaveText("Asking gpt-oss:20b… (can take a minute)");
  await expect(page.locator("#parse-status")).toContainText("AI unavailable, used the built-in parser", { timeout: 15000 });
  await expect(page.locator("#structure")).toHaveValue(/dissolve in/);
});
