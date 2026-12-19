// Copy the build (dist/) to dist-test/ and replace its data with the fixture data. Runs with
// Node's type stripping: `node tests/web/prepare.ts` (Node 22.18+).
import { cpSync, existsSync, rmSync } from "node:fs";

if (!existsSync("dist/index.html")) {
  console.error("dist/ missing – run `pnpm build` first");
  process.exit(1);
}
rmSync("dist-test", { recursive: true, force: true });
cpSync("dist", "dist-test", { recursive: true });
rmSync("dist-test/data", { recursive: true, force: true });
cpSync("tests/web/fixtures/data", "dist-test/data", { recursive: true });
console.log("dist-test/ ready with fixture data");
