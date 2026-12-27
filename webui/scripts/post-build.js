// Vite empties the output folder on every build, so copy the readme back in afterwards.
import { copyFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
copyFileSync(join(here, "..", "UI-README.md"), join(here, "..", "..", "ui", "README.md"));
console.log("copied UI-README.md to ui/README.md");
