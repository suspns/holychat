import { build } from "esbuild";
import fs from "node:fs";
const check = process.argv.includes("--check");
import { options } from "./options.mjs";
if (check) {
  await build({
    ...options,
    entryPoints: ["src/check.js"],
    outfile: ".check.cjs",
  });
  await import("./.check.cjs");
  await globalThis.checks;
  fs.unlinkSync(".check.cjs");
  console.log("PASS protocol, integrity, key changes, replay and recovery");
} else {
  fs.rmSync("dist", { force: true, recursive: true });
  fs.cpSync("public", "dist", { recursive: true });
  await build({
    ...options,
    entryPoints: ["src/app.js"],
    outfile: "dist/app.js",
  });
}
