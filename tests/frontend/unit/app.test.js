import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeServer } from "./fake-server.js";

const html = readFileSync("src/recipe_formatter/static/index.html", "utf8");
const bodyHtml = html.match(/<body>([\s\S]*)<\/body>/)[1].replace(/<script[\s\S]*?<\/script>/, "");

let app;
let server;
const listeners = [];
const $ = (s) => document.querySelector(s);
const flush = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setTimeout(r, 0)); };
const type = (sel, value, event = "input") => {
  $(sel).value = value;
  $(sel).dispatchEvent(new Event(event));
};
const listTitles = () => [...document.querySelectorAll("#recipe-list li span")].map((s) => s.textContent);
const apiCalls = (method, prefix) => server.calls.filter((c) => c.method === method && c.url.startsWith(prefix));

async function boot({ llm = true, seed = [], overrides = {} } = {}) {
  vi.resetModules();
  localStorage.clear();
  document.body.innerHTML = bodyHtml;
  server = fakeServer({ llm });
  for (const t of seed) server.add(t);
  Object.assign(server.overrides, overrides);
  vi.stubGlobal("fetch", server.fetch);
  app = await import("../../../src/recipe_formatter/static/app.js");
  await app.ready;
  return app;
}

beforeEach(() => {
  // Each test re-imports the module; drop the document/window listeners the
  // previous import added so old copies don't react to this test's events.
  for (const target of [document, window]) {
    const orig = target.addEventListener.bind(target);
    vi.spyOn(target, "addEventListener").mockImplementation((t, fn, o) => {
      listeners.push([target, t, fn, o]);
      orig(t, fn, o);
    });
  }
});

afterEach(() => {
  // A debounced preview left pending would fire during a later test.
  app?.cancelPreview();
  for (const [target, t, fn, o] of listeners.splice(0)) target.removeEventListener(t, fn, o);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("startup", () => {
  it("shows the AI button when the server has a model", async () => {
    await boot({ llm: true });
    expect($("#parse-llm-btn").hidden).toBe(false);
    expect($("#parse-llm-btn").title).toBe("Uses gpt-oss:20b via Ollama");
  });

  it("keeps the AI button hidden when AI is disabled", async () => {
    await boot({ llm: false });
    expect($("#parse-llm-btn").hidden).toBe(true);
    expect($("#llm-model").hidden).toBe(true);
    expect(apiCalls("GET", "/api/models")).toEqual([]);
  });

  it("offers the installed models, defaulting to the server's", async () => {
    await boot();
    const options = [...$("#llm-model").options].map((o) => o.value);
    expect(options).toEqual(["gpt-oss:20b", "qwen3:8b"]);
    expect($("#llm-model").hidden).toBe(false);
    expect($("#llm-model").value).toBe("gpt-oss:20b");
  });

  it("remembers the chosen model across reloads", async () => {
    await boot();
    type("#llm-model", "qwen3:8b", "change");
    expect($("#parse-llm-btn").title).toBe("Uses qwen3:8b via Ollama");
    expect(localStorage.getItem("recipe-formatter.llm-model")).toBe("qwen3:8b");

    vi.resetModules();
    document.body.innerHTML = bodyHtml;
    app = await import("../../../src/recipe_formatter/static/app.js");
    await app.ready;
    expect($("#llm-model").value).toBe("qwen3:8b");
    expect($("#parse-llm-btn").title).toBe("Uses qwen3:8b via Ollama");
  });

  it("ignores a remembered model that is no longer installed", async () => {
    localStorage.setItem("recipe-formatter.llm-model", "gone:1b");
    vi.resetModules();
    document.body.innerHTML = bodyHtml;
    server = fakeServer();
    vi.stubGlobal("fetch", server.fetch);
    app = await import("../../../src/recipe_formatter/static/app.js");
    await app.ready;
    expect($("#llm-model").value).toBe("gpt-oss:20b");
  });

  it("falls back to the default model when the list can't be fetched", async () => {
    await boot({ overrides: { "GET /api/models": () => server.json({ detail: "down" }, 502) } });
    expect([...$("#llm-model").options].map((o) => o.value)).toEqual(["gpt-oss:20b"]);
    expect($("#llm-model").value).toBe("gpt-oss:20b");
  });

  it("lists saved recipes and an empty-state message", async () => {
    await boot({ seed: ["Brownies", "Apple pie"] });
    expect(listTitles()).toEqual(["Brownies", "Apple pie"]);
    expect($("#count").textContent).toBe("2 recipes");
    await boot();
    expect($("#recipe-list").textContent).toBe("No recipes yet. Paste one to start.");
    expect($("#count").textContent).toBe("0 recipes");
  });
});

describe("api()", () => {
  beforeEach(() => boot());

  it("sends JSON bodies and decodes JSON or text replies", async () => {
    const r = await app.api("POST", "/api/recipes", { structure: "# X\na\n" });
    expect(r.title).toBe("X");
    expect(server.calls.at(-1).body).toEqual({ structure: "# X\na\n" });
    expect(await app.api("POST", "/api/preview", { structure: "abc" })).toContain("<svg");
    expect(await app.api("DELETE", `/api/recipes/${r.id}`)).toBeNull();
  });

  it("treats a reply without a content type as text", async () => {
    const res = new Response("hi");
    res.headers.delete("content-type");
    server.overrides["GET /plain"] = () => res;
    expect(await app.api("GET", "/plain")).toBe("hi");
  });

  const reply = (body, status, statusText, type = "application/json") =>
    () => new Response(body, { status, statusText, headers: { "content-type": type } });

  it.each([
    ["detail string", reply('{"detail":"bad thing"}', 422, "Unprocessable"), "bad thing"],
    ["detail object", reply('{"detail":[{"loc":1}]}', 422, "Unprocessable"), '[{"loc":1}]'],
    ["no detail", reply("{}", 500, "Internal Server Error"), "Internal Server Error"],
    ["not JSON", reply("<html>", 502, "Bad Gateway", "text/html"), "Bad Gateway"],
  ])("raises the server's message: %s", async (_, respond, msg) => {
    server.overrides["GET /x"] = respond;
    await expect(app.api("GET", "/x")).rejects.toThrow(msg);
  });
});

describe("recipe list and print selection", () => {
  beforeEach(() => boot({ seed: ["Brownies", "Cookies", "Pie"] }));

  it("filters by search and says when nothing matches", async () => {
    type("#search", "cook");
    await flush();
    expect(listTitles()).toEqual(["Cookies"]);
    type("#search", "zzz");
    await flush();
    expect($("#recipe-list").textContent).toBe("No matches.");
    expect($("#select-all").checked).toBe(false);
  });

  it("selects cards for printing one at a time and all at once", async () => {
    expect($("#print-btn").disabled).toBe(true);
    expect($("#print-hint").textContent).toBe("Tick recipes in the list to print them.");
    const boxes = () => document.querySelectorAll("#recipe-list input");
    boxes()[0].click();
    expect($("#print-hint").textContent).toBe("1 card selected.");
    expect($("#print-btn").disabled).toBe(false);
    expect(server.calls.filter((c) => c.url.startsWith("/api/recipes/")).length).toBe(0); // click didn't open it
    boxes()[1].click();
    expect($("#print-hint").textContent).toBe("2 cards selected.");
    boxes()[1].click();
    expect($("#print-hint").textContent).toBe("1 card selected.");

    $("#select-all").checked = true;
    $("#select-all").dispatchEvent(new Event("change"));
    await flush();
    expect([...boxes()].every((b) => b.checked)).toBe(true);
    expect($("#select-all").checked).toBe(true);
    $("#select-all").checked = false;
    $("#select-all").dispatchEvent(new Event("change"));
    await flush();
    expect([...boxes()].some((b) => b.checked)).toBe(false);
  });

  it("opens the print view and downloads a sheet PDF with the chosen options", async () => {
    const open = vi.spyOn(app.nav, "open").mockImplementation(() => {});
    const go = vi.spyOn(app.nav, "go").mockImplementation(() => {});
    document.querySelectorAll("#recipe-list input")[0].click();
    document.querySelectorAll("#recipe-list input")[2].click();
    $("#per-page").value = "2";
    $("#paper").value = "a4";
    $("#landscape").checked = true;
    $("#cut-lines").checked = false;
    $("#print-btn").click();
    expect(open).toHaveBeenCalledWith("/print?ids=1%2C3&per_page=2&paper=a4&landscape=true&cut_lines=false");
    $("#sheet-pdf-btn").click();
    expect(go).toHaveBeenCalledWith("/api/sheet.pdf?ids=1%2C3&per_page=2&paper=a4&landscape=true&cut_lines=false");
  });

  it("marks the open recipe in the list", async () => {
    document.querySelectorAll("#recipe-list li")[1].click();
    await flush();
    const active = [...document.querySelectorAll("#recipe-list li.active span")].map((s) => s.textContent);
    expect(active).toEqual(["Cookies"]);
  });
});

describe("editing", () => {
  it("opens a recipe into the editor", async () => {
    await boot({ seed: ["Brownies"] });
    server.recipes.get(1).source_text = "pasted";
    await app.openRecipe(1);
    expect($("#source").value).toBe("pasted");
    expect($("#structure").value).toBe("# Brownies\nmix\n  a\n");
    expect($("#delete-btn").disabled).toBe(false);
    expect($("#save-status").textContent).toBe("Saved");
    expect($("#preview svg")).not.toBeNull();
    const before = server.calls.length;
    await app.openRecipe(1); // already open: no reload
    expect(server.calls.length).toBe(before);
  });

  it("asks before discarding unsaved changes", async () => {
    await boot({ seed: ["A", "B"] });
    await app.openRecipe(1);
    type("#structure", "# A edited\nx\n");
    expect($("#save-status").textContent).toBe("Unsaved changes");
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await app.openRecipe(2);
    expect($("#structure").value).toBe("# A edited\nx\n");
    await app.newRecipe();
    expect($("#structure").value).toBe("# A edited\nx\n");
    confirm.mockReturnValue(true);
    await app.openRecipe(2);
    expect($("#structure").value).toBe("# B\nmix\n  a\n");
    expect(confirm).toHaveBeenCalledWith("Discard unsaved changes?");
  });

  it("starts a new recipe from the button", async () => {
    await boot({ seed: ["A"] });
    await app.openRecipe(1);
    $("#new-btn").click();
    await flush();
    expect(app.state.id).toBeNull();
    expect($("#structure").value).toBe("");
    expect($("#delete-btn").disabled).toBe(true);
    expect($("#preview").textContent).toBe("The card appears here.");
    expect($("#save-status").textContent).toBe("");
    expect(document.activeElement).toBe($("#source"));
  });

  it("marks the recipe dirty when the pasted text changes", async () => {
    await boot();
    type("#source", "new text");
    expect(app.state.dirty).toBe(true);
  });

  it("indents with Tab instead of leaving the field", async () => {
    await boot();
    vi.useFakeTimers();
    const ta = $("#structure");
    ta.value = "mix\na";
    ta.selectionStart = ta.selectionEnd = 4;
    const tab = new KeyboardEvent("keydown", { key: "Tab", cancelable: true });
    ta.dispatchEvent(tab);
    expect(tab.defaultPrevented).toBe(true);
    expect(ta.value).toBe("mix\n  a");
    expect(ta.selectionStart).toBe(6);
    expect(app.state.dirty).toBe(true);
    const other = new KeyboardEvent("keydown", { key: "a", cancelable: true });
    ta.dispatchEvent(other);
    expect(other.defaultPrevented).toBe(false);
    vi.useRealTimers();
  });
});

describe("formatting pasted text", () => {
  beforeEach(() => boot());

  it("needs some text first", async () => {
    $("#parse-btn").click();
    await flush();
    expect($("#parse-status").textContent).toBe("Paste a recipe first.");
    expect(apiCalls("POST", "/api/parse")).toHaveLength(0);
  });

  it("formats with the built-in parser and previews", async () => {
    type("#source", "Toast\n1 slice bread");
    $("#parse-btn").click();
    expect($("#parse-status").textContent).toBe("Formatting…");
    expect($("#parse-btn").disabled).toBe(true);
    await flush();
    expect($("#structure").value).toBe("# Parsed\nmix\n  Toast\n");
    expect($("#parse-status").textContent).toBe("Done. Check the structure, then save.");
    expect($("#parse-btn").disabled).toBe(false);
    expect($("#preview svg")).not.toBeNull();
    expect(app.state.dirty).toBe(true);
    expect(apiCalls("POST", "/api/parse")[0].body).toEqual({ text: "Toast\n1 slice bread", method: "heuristic" });
  });

  it("formats with AI and reports a fallback", async () => {
    type("#source", "Toast");
    $("#parse-llm-btn").click();
    expect($("#parse-status").textContent).toBe("Asking gpt-oss:20b… (can take a minute)");
    expect($("#llm-model").disabled).toBe(true);
    await flush();
    expect(apiCalls("POST", "/api/parse")[0].body).toEqual({ text: "Toast", method: "llm", model: "gpt-oss:20b" });
    expect($("#llm-model").disabled).toBe(false);

    server.overrides["POST /api/parse"] = () =>
      server.json({ structure: "x\n", method: "heuristic", warning: "timed out" });
    $("#parse-llm-btn").click();
    await flush();
    expect($("#parse-status").textContent).toBe("AI unavailable, used the built-in parser: timed out");
    expect($("#parse-status").style.color).toBe("var(--danger)");
  });

  it("shows server errors", async () => {
    server.overrides["POST /api/parse"] = () => server.json({ detail: "parser exploded" }, 500);
    type("#source", "Toast");
    $("#parse-btn").click();
    await flush();
    expect($("#parse-status").textContent).toBe("parser exploded");
    expect($("#parse-llm-btn").disabled).toBe(false);
  });

  it("asks before replacing a saved recipe's structure", async () => {
    server.add("Saved");
    await app.openRecipe(1);
    type("#source", "Toast");
    app.state.dirty = false;
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await app.parse("heuristic");
    expect($("#structure").value).toBe("# Saved\nmix\n  a\n");
    confirm.mockReturnValue(true);
    await app.parse("heuristic");
    expect($("#structure").value).toBe("# Parsed\nmix\n  Toast\n");
  });
});

describe("live preview", () => {
  beforeEach(() => boot());

  it("re-renders shortly after typing", async () => {
    vi.useFakeTimers();
    type("#structure", "mix\n  a\n");
    type("#structure", "mix\n  ab\n");
    expect(apiCalls("POST", "/api/preview")).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(250);
    expect(apiCalls("POST", "/api/preview")).toHaveLength(1);
    expect(apiCalls("POST", "/api/preview")[0].body.structure).toBe("mix\n  ab\n");
  });

  it("clears the preview for an empty structure", async () => {
    $("#preview").textContent = "old";
    await app.refreshPreview();
    expect($("#preview").textContent).toBe("The card appears here.");
  });

  it("shows structure errors, and clears them once fixed", async () => {
    server.overrides["POST /api/preview"] = () => server.json({ detail: "structure: line 3: bad indent" }, 422);
    $("#structure").value = "a\n    b\n  c";
    await app.refreshPreview();
    expect($("#preview-error").textContent).toBe("structure: line 3: bad indent");
    delete server.overrides["POST /api/preview"];
    await app.refreshPreview();
    expect($("#preview-error").textContent).toBe("");
  });

  it("ignores replies that arrive after a newer edit", async () => {
    let release;
    const gate = new Promise((r) => { release = r; });
    server.overrides["POST /api/preview"] = async ({ body }) => {
      if (body.structure === "slow") await gate;
      return new Response(`<svg xmlns="http://www.w3.org/2000/svg"><text>${body.structure}</text></svg>`,
        { headers: { "content-type": "image/svg+xml" } });
    };
    $("#structure").value = "slow";
    const first = app.refreshPreview();
    $("#structure").value = "fast";
    await app.refreshPreview();
    release();
    await first;
    expect($("#preview").textContent).toBe("fast");

    // A stale failure doesn't overwrite the current state either.
    let fail;
    const failGate = new Promise((r) => { fail = r; });
    server.overrides["POST /api/preview"] = async ({ body }) => {
      if (body.structure === "slow") { await failGate; return server.json({ detail: "stale error" }, 422); }
      return new Response("<svg xmlns='http://www.w3.org/2000/svg'/>", { headers: { "content-type": "image/svg+xml" } });
    };
    $("#structure").value = "slow";
    const stale = app.refreshPreview();
    $("#structure").value = "fine";
    await app.refreshPreview();
    fail();
    await stale;
    expect($("#preview-error").textContent).toBe("");
  });
});

describe("saving, deleting and exporting", () => {
  beforeEach(() => boot());

  it("refuses to save an empty recipe", async () => {
    expect(await app.save()).toBe(false);
    expect($("#save-status").textContent).toBe("Nothing to save.");
  });

  it("creates, then updates, the same recipe", async () => {
    type("#source", "pasted");
    type("#structure", "# Toast\nmix\n  bread\n");
    $("#save-btn").click();
    await flush();
    expect(apiCalls("POST", "/api/recipes")).toHaveLength(1);
    expect(listTitles()).toEqual(["Toast"]);
    expect($("#save-status").textContent).toBe("Saved");
    expect($("#delete-btn").disabled).toBe(false);

    type("#structure", "# Toast 2\nmix\n  bread\n");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "s", ctrlKey: true, cancelable: true }));
    await flush();
    expect(apiCalls("PUT", "/api/recipes/1")).toHaveLength(1);
    expect(listTitles()).toEqual(["Toast 2"]);
  });

  it("saves with Cmd+S and ignores other shortcuts", async () => {
    type("#structure", "# A\nx\n");
    const plainS = new KeyboardEvent("keydown", { key: "s", cancelable: true });
    document.dispatchEvent(plainS);
    const ctrlA = new KeyboardEvent("keydown", { key: "a", ctrlKey: true, cancelable: true });
    document.dispatchEvent(ctrlA);
    await flush();
    expect(apiCalls("POST", "/api/recipes")).toHaveLength(0);
    expect(plainS.defaultPrevented || ctrlA.defaultPrevented).toBe(false);
    const cmdS = new KeyboardEvent("keydown", { key: "s", metaKey: true, cancelable: true });
    document.dispatchEvent(cmdS);
    await flush();
    expect(cmdS.defaultPrevented).toBe(true);
    expect(apiCalls("POST", "/api/recipes")).toHaveLength(1);
  });

  it("shows save errors", async () => {
    server.overrides["POST /api/recipes"] = () => server.json({ detail: "structure: line 2: oops" }, 422);
    type("#structure", "x");
    expect(await app.save()).toBe(false);
    expect($("#save-status").textContent).toBe("structure: line 2: oops");
  });

  it("deletes after confirmation", async () => {
    server.add("Doomed");
    await app.loadList();
    await app.openRecipe(1);
    document.querySelector("#recipe-list input").click();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    $("#delete-btn").click();
    await flush();
    expect(server.recipes.size).toBe(1);
    expect(confirm).toHaveBeenCalledWith('Delete "Doomed"? This cannot be undone.');
    confirm.mockReturnValue(true);
    $("#delete-btn").click();
    await flush();
    expect(server.recipes.size).toBe(0);
    expect(app.state.id).toBeNull();
    expect(app.state.selected.size).toBe(0);
    expect($("#recipe-list").textContent).toBe("No recipes yet. Paste one to start.");
  });

  it("names an unlisted recipe generically when deleting, and does nothing when unsaved", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await app.remove();
    expect(confirm).not.toHaveBeenCalled();
    server.add("Hidden");
    await app.openRecipe(1);
    type("#search", "nothing matches");
    await flush();
    await app.remove();
    expect(confirm).toHaveBeenCalledWith('Delete "this recipe"? This cannot be undone.');
  });

  it("downloads cards, saving first when needed", async () => {
    const go = vi.spyOn(app.nav, "go").mockImplementation(() => {});
    document.querySelector('.export[data-fmt="png"]').click(); // nothing to save yet
    await flush();
    expect(go).not.toHaveBeenCalled();

    type("#structure", "# Card\nx\n");
    document.querySelector('.export[data-fmt="pdf"]').click();
    await flush();
    expect(go).toHaveBeenLastCalledWith("/api/recipes/1/card.pdf");
    expect(apiCalls("POST", "/api/recipes")).toHaveLength(1);

    document.querySelector('.export[data-fmt="svg"]').click(); // clean: no re-save
    await flush();
    expect(go).toHaveBeenLastCalledWith("/api/recipes/1/card.svg");
    expect(apiCalls("PUT", "/api/recipes/1")).toHaveLength(0);
  });

  it("warns before leaving with unsaved changes", async () => {
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
    type("#structure", "x");
    const dirty = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
  });
});

describe("navigation helpers", () => {
  beforeEach(() => boot());

  it("opens the print view in a new tab", () => {
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    app.nav.open("/print?ids=1");
    expect(open).toHaveBeenCalledWith("/print?ids=1", "_blank");
  });

  it("navigates the page for downloads", () => {
    app.nav.go("#download");
    expect(window.location.hash).toBe("#download");
  });
});
