// Recipe Formatter front end. An ES module: importing it wires up the page,
// and the exports exist so the unit tests can drive each piece directly.

export const $ = (sel) => document.querySelector(sel);
export const state = { id: null, dirty: false, selected: new Set(), recipes: [] };

const EMPTY_PREVIEW = '<p class="hint">The card appears here.</p>';
const PRINT_HINT = "Tick recipes in the list to print them.";
const MODEL_KEY = "recipe-formatter.llm-model";

// Page navigation, behind an object so tests can replace it.
export const nav = {
  go(url) { window.location.assign(url); },
  open(url) { window.open(url, "_blank"); },
};

export async function api(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* not json */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}

export function setStatus(el, text, isError = false) {
  el.textContent = text;
  el.style.color = isError ? "var(--danger)" : "";
}

export function markDirty(dirty) {
  state.dirty = dirty;
  setStatus($("#save-status"), dirty ? "Unsaved changes" : state.id ? "Saved" : "");
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// --- list -------------------------------------------------------------------

export async function loadList() {
  const q = $("#search").value.trim();
  state.recipes = await api("GET", `/api/recipes?q=${encodeURIComponent(q)}`);
  const ul = $("#recipe-list");
  ul.replaceChildren();
  if (!state.recipes.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = q ? "No matches." : "No recipes yet. Paste one to start.";
    ul.append(li);
  }
  for (const r of state.recipes) {
    const li = document.createElement("li");
    li.classList.toggle("active", r.id === state.id);
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = state.selected.has(r.id);
    cb.title = "Select for printing";
    cb.addEventListener("click", (e) => e.stopPropagation());
    cb.addEventListener("change", () => {
      if (cb.checked) state.selected.add(r.id);
      else state.selected.delete(r.id);
      updatePrintBox();
    });
    const span = document.createElement("span");
    span.textContent = r.title;
    li.append(cb, span);
    li.addEventListener("click", () => openRecipe(r.id));
    ul.append(li);
  }
  $("#count").textContent = plural(state.recipes.length, "recipe");
  updatePrintBox();
}

export function updatePrintBox() {
  const n = state.selected.size;
  $("#print-btn").disabled = $("#sheet-pdf-btn").disabled = n === 0;
  $("#print-hint").textContent = n ? `${plural(n, "card")} selected.` : PRINT_HINT;
  const visible = state.recipes.map((r) => r.id);
  $("#select-all").checked = visible.length > 0 && visible.every((id) => state.selected.has(id));
}

// --- editor -----------------------------------------------------------------

export function confirmDiscard() {
  return !state.dirty || window.confirm("Discard unsaved changes?");
}

export async function openRecipe(id) {
  if (id === state.id || !confirmDiscard()) return;
  const r = await api("GET", `/api/recipes/${id}`);
  state.id = r.id;
  $("#source").value = r.source_text;
  $("#structure").value = r.structure;
  $("#delete-btn").disabled = false;
  markDirty(false);
  setStatus($("#parse-status"), "");
  await Promise.all([refreshPreview(), loadList()]);
}

export async function newRecipe() {
  if (!confirmDiscard()) return;
  state.id = null;
  $("#source").value = "";
  $("#structure").value = "";
  $("#delete-btn").disabled = true;
  $("#preview").innerHTML = EMPTY_PREVIEW;
  setStatus($("#preview-error"), "");
  setStatus($("#parse-status"), "");
  markDirty(false);
  $("#source").focus();
  await loadList();
}

// --- AI model choice ----------------------------------------------------------

export function chooseModel(name) {
  localStorage.setItem(MODEL_KEY, name);
  $("#parse-llm-btn").title = `Uses ${name} via Ollama`;
}

// Fill the model menu from the Ollama server, keeping the server's default and
// the user's last choice (remembered in this browser) when they are installed.
export async function loadModels(defaultModel) {
  let models = [];
  try {
    models = (await api("GET", "/api/models")).models;
  } catch { /* list unavailable: offer the default alone */ }
  const names = [...new Set([defaultModel, ...models])];
  const sel = $("#llm-model");
  sel.replaceChildren(...names.map((n) => new Option(n, n)));
  const saved = localStorage.getItem(MODEL_KEY);
  sel.value = names.includes(saved) ? saved : defaultModel;
  sel.hidden = false;
  $("#parse-llm-btn").title = `Uses ${sel.value} via Ollama`;
}

export async function parse(method) {
  const text = $("#source").value;
  if (!text.trim()) return setStatus($("#parse-status"), "Paste a recipe first.", true);
  if (state.id && !state.dirty &&
      !window.confirm("Replace the saved card structure with a fresh parse?")) return;
  const buttons = [$("#parse-btn"), $("#parse-llm-btn"), $("#llm-model")];
  const body = { text, method };
  if (method === "llm") body.model = $("#llm-model").value;
  setStatus($("#parse-status"),
    method === "llm" ? `Asking ${body.model}… (can take a minute)` : "Formatting…");
  for (const b of buttons) b.disabled = true;
  try {
    const res = await api("POST", "/api/parse", body);
    $("#structure").value = res.structure;
    markDirty(true);
    setStatus($("#parse-status"), res.warning
      ? `AI unavailable, used the built-in parser: ${res.warning}`
      : "Done. Check the structure, then save.", Boolean(res.warning));
    await refreshPreview();
  } catch (e) {
    setStatus($("#parse-status"), e.message, true);
  } finally {
    for (const b of buttons) b.disabled = false;
  }
}

let previewTimer = null;
let previewSeq = 0;

export function schedulePreview(delay = 250) {
  cancelPreview();
  previewTimer = setTimeout(refreshPreview, delay);
}

export function cancelPreview() {
  clearTimeout(previewTimer);
}

export async function refreshPreview() {
  const structure = $("#structure").value;
  const seq = ++previewSeq;
  if (!structure.trim()) {
    $("#preview").innerHTML = EMPTY_PREVIEW;
    return;
  }
  try {
    const svg = await api("POST", "/api/preview", { structure });
    if (seq !== previewSeq) return; // a newer edit is already rendering
    // Parsed as SVG (never as HTML), so nothing in it can run as script.
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    $("#preview").replaceChildren(document.importNode(doc.documentElement, true));
    setStatus($("#preview-error"), "");
  } catch (e) {
    if (seq === previewSeq) setStatus($("#preview-error"), e.message, true);
  }
}

export async function save() {
  const body = { source_text: $("#source").value, structure: $("#structure").value };
  if (!body.structure.trim() && !body.source_text.trim()) {
    setStatus($("#save-status"), "Nothing to save.", true);
    return false;
  }
  try {
    const r = state.id
      ? await api("PUT", `/api/recipes/${state.id}`, body)
      : await api("POST", "/api/recipes", body);
    state.id = r.id;
    $("#structure").value = r.structure;
    $("#delete-btn").disabled = false;
    markDirty(false);
    await Promise.all([loadList(), refreshPreview()]);
    return true;
  } catch (e) {
    setStatus($("#save-status"), e.message, true);
    return false;
  }
}

export async function remove() {
  if (!state.id) return;
  const title = state.recipes.find((r) => r.id === state.id)?.title ?? "this recipe";
  if (!window.confirm(`Delete "${title}"? This cannot be undone.`)) return;
  await api("DELETE", `/api/recipes/${state.id}`);
  state.selected.delete(state.id);
  state.dirty = false;
  await newRecipe();
}

export async function exportCard(fmt) {
  if ((state.dirty || !state.id) && !(await save())) return;
  nav.go(`/api/recipes/${state.id}/card.${fmt}`);
}

export function sheetParams() {
  return new URLSearchParams({
    ids: [...state.selected].join(","),
    per_page: $("#per-page").value,
    paper: $("#paper").value,
    landscape: $("#landscape").checked,
    cut_lines: $("#cut-lines").checked,
  }).toString();
}

export function indentOnTab(e) {
  if (e.key !== "Tab") return;
  e.preventDefault();
  const ta = e.target;
  const { selectionStart: s, selectionEnd: end, value } = ta;
  ta.value = value.slice(0, s) + "  " + value.slice(end);
  ta.selectionStart = ta.selectionEnd = s + 2;
  markDirty(true);
  schedulePreview();
}

// --- wiring -----------------------------------------------------------------

$("#new-btn").addEventListener("click", newRecipe);
$("#search").addEventListener("input", loadList);
$("#select-all").addEventListener("change", (e) => {
  for (const r of state.recipes) {
    if (e.target.checked) state.selected.add(r.id);
    else state.selected.delete(r.id);
  }
  loadList();
});
$("#parse-btn").addEventListener("click", () => parse("heuristic"));
$("#parse-llm-btn").addEventListener("click", () => parse("llm"));
$("#llm-model").addEventListener("change", (e) => chooseModel(e.target.value));
$("#structure").addEventListener("input", () => { markDirty(true); schedulePreview(); });
$("#structure").addEventListener("keydown", indentOnTab);
$("#source").addEventListener("input", () => markDirty(true));
$("#save-btn").addEventListener("click", save);
$("#delete-btn").addEventListener("click", remove);
for (const b of document.querySelectorAll(".export")) {
  b.addEventListener("click", () => exportCard(b.dataset.fmt));
}
$("#print-btn").addEventListener("click", () => nav.open(`/print?${sheetParams()}`));
$("#sheet-pdf-btn").addEventListener("click", () => nav.go(`/api/sheet.pdf?${sheetParams()}`));
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "s") {
    e.preventDefault();
    save();
  }
});
window.addEventListener("beforeunload", (e) => { if (state.dirty) e.preventDefault(); });

export const ready = (async () => {
  const cfg = await api("GET", "/api/config");
  if (cfg.llm_enabled) {
    $("#parse-llm-btn").hidden = false;
    await loadModels(cfg.llm_model);
  }
  await loadList();
})();
