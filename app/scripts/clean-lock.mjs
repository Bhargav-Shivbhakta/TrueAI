// npm writes funding links (opencollective.com, ...) into package-lock.json. They are not dependencies, and the
// compliance check only allows approved hosts in this folder, so they are removed after every lockfile update.
// Usage: npm run lock
import { readFileSync, writeFileSync } from "node:fs";

const path = new URL("../package-lock.json", import.meta.url);
const lock = JSON.parse(readFileSync(path, "utf8"));
for (const pkg of Object.values(lock.packages ?? {})) delete pkg.funding;
writeFileSync(path, JSON.stringify(lock, null, 2) + "\n");
const left = [...JSON.stringify(lock).matchAll(/https?:\/\/[^"\\\s]+/g)].map((m) => m[0]);
if (left.length) {
  console.error("URLs still in package-lock.json:", left.slice(0, 5));
  process.exit(1);
}
