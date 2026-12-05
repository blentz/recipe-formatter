import { rmSync } from "node:fs";

export default function teardown() {
  for (const suffix of ["", "-wal", "-shm"]) rmSync(process.env.E2E_DB + suffix, { force: true });
}
