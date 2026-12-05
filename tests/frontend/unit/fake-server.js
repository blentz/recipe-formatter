// In-memory stand-in for the JSON API, enough for the front end to run against.
export function fakeServer({ llm = true } = {}) {
  const recipes = new Map();
  let nextId = 1;
  const calls = [];
  const overrides = {};

  const json = (body, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  const titleOf = (s) => (s.match(/^# (.*)$/m) || [null, "Untitled recipe"])[1];

  function add(title, structure = `# ${title}\nmix\n  a\n`, source_text = "") {
    const r = { id: nextId++, title, structure, source_text };
    recipes.set(r.id, r);
    return r;
  }

  async function fetch(url, opts = {}) {
    const method = opts.method || "GET";
    const body = opts.body ? JSON.parse(opts.body) : undefined;
    calls.push({ method, url, body });
    const path = url.split("?")[0];
    const override = overrides[`${method} ${path}`];
    if (override) return override({ url, body });

    const q = new URL(url, "http://x").searchParams.get("q") || "";
    const idMatch = path.match(/^\/api\/recipes\/(\d+)$/);
    const rec = idMatch && recipes.get(Number(idMatch[1]));

    if (method === "GET" && path === "/api/config") return json({ llm_enabled: llm, llm_model: "gpt-oss:20b" });
    if (method === "GET" && path === "/api/models") return json({ models: ["gpt-oss:20b", "qwen3:8b"] });
    if (method === "GET" && path === "/api/recipes")
      return json([...recipes.values()].filter((r) => r.title.toLowerCase().includes(q.toLowerCase())));
    if (method === "POST" && path === "/api/recipes") {
      return json(add(titleOf(body.structure), body.structure, body.source_text), 201);
    }
    if (idMatch && !rec) return json({ detail: "recipe not found" }, 404);
    if (method === "GET" && rec) return json(rec);
    if (method === "PUT" && rec) {
      Object.assign(rec, body, { title: titleOf(body.structure) });
      return json(rec);
    }
    if (method === "DELETE" && rec) {
      recipes.delete(rec.id);
      return new Response(null, { status: 204 });
    }
    if (method === "POST" && path === "/api/parse")
      return json({ structure: `# Parsed\nmix\n  ${body.text.split("\n")[0]}\n`, method: body.method });
    if (method === "POST" && path === "/api/preview")
      return new Response(`<svg xmlns="http://www.w3.org/2000/svg"><text>${body.structure.length}</text></svg>`,
        { headers: { "content-type": "image/svg+xml" } });
    throw new Error(`fake server: no route for ${method} ${url}`);
  }

  return { fetch, calls, overrides, recipes, add, json };
}
