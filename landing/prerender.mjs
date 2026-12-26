// Puts the page's text into the built HTML, so it can be read without JavaScript.
import { readFileSync, rmSync, writeFileSync } from "node:fs";
import { render } from "./dist-ssr/entry-server.js";

for (const [file, lang] of [["dist/index.html", "en"], ["dist/ta/index.html", "ta"]]) {
  const html = readFileSync(file, "utf8");
  const out = html.replace('<div id="root"></div>', () => `<div id="root">${render(lang)}</div>`);
  if (out === html) throw new Error(`No root element in ${file}`);
  writeFileSync(file, out);
}
rmSync("dist-ssr", { recursive: true });
