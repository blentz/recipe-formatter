import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

const PORT = Number(process.env.E2E_PORT || 8766);
const DB = process.env.E2E_DB || join(tmpdir(), `recipe-formatter-e2e-${process.pid}.db`);
process.env.E2E_DB = DB; // shared with the teardown, which deletes it

export default defineConfig({
  testDir: "tests/frontend/e2e",
  globalTeardown: "./tests/frontend/e2e/teardown.js",
  workers: 1, // one shared server and database
  fullyParallel: false,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    acceptDownloads: true,
    launchOptions: {
      // Use a system Chromium when given (no browser download needed).
      executablePath: process.env.PW_CHROMIUM || undefined,
    },
  },
  webServer: {
    command: `uv run recipe-formatter serve --port ${PORT} --db ${DB}`,
    url: `http://127.0.0.1:${PORT}/api/config`,
    reuseExistingServer: false,
    env: {
      // AI is "enabled" but unreachable, so the fallback path is exercised for real.
      RF_OLLAMA_URL: "http://127.0.0.1:9",
      RF_OLLAMA_TIMEOUT: "3",
    },
  },
});
