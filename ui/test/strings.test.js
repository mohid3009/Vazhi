// Each language stands alone: no Tamil in the English view, no English in the Tamil view.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

globalThis.localStorage = {};
globalThis.document = { documentElement: {} };
const { TEXTS, said } = await import("../src/strings.js");

test("no text mixes the two languages", () => {
  for (const [key, [en, ta]] of Object.entries(TEXTS)) {
    assert.doesNotMatch(en, /[\u0b80-\u0bff]/, key);
    assert.doesNotMatch(ta.replace(/\{+[\w ]+\}+/g, ""), /[A-Za-z]/, key);      // {n} is a value, {{account number}} must be typed like that
  }
});
test("every message the backend can send has a Tamil wording", () => {
  const src = (f) => readFileSync(new URL(`../../app/${f}.py`, import.meta.url), "utf8");
  const found = [...(src("parse") + src("intake") + src("ocr")).matchAll(/(?:"reason": |Unreadable\(|warnings\.append\(|_fail\(f, |_give_up\(f, |reason = %s WHERE id = %s", )f?"([^"]+)"/g), ...src("docs").matchAll(/BadTemplate\("([^"]+)"/g),
    ...src("main").matchAll(/(?:log\(case, |audit\((?:me\["username"\]|user\["username"\]|name), )f?"([^"]+)"/g)].map((m) => m[1]).filter((x) => /[a-z]/i.test(x.replace(/\{[^{}]+\}/g, ""))).map((x) => x.replace("{s.status}", "closed").replace(/\{[^{}]+\}(?!\})/g, "7"));
  assert.ok(found.length > 45, String(found.length));
  for (const text of found) assert.notEqual(said(text, "ta"), text, text);
});
test("a reason inside a message is translated too", () => {
  assert.doesNotMatch(said("The last import failed: No Bank Statement heading row was found. The earlier records are still in use.", "ta"), /[A-Za-z]/);
});
