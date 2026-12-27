// Talking to the backend, building elements, and showing source records.
import { icon } from "./icons.js";
import { has, said, t, lang } from "./strings.js";

let onSignedOut = () => {};
export const whenSignedOut = (fn) => { onSignedOut = fn; };

export const inWindow = window.__TAURI__?.core;       // the desktop window; absent in a browser

export async function api(path, { body, method, background, form } = {}) {
  const r = await fetch("/api" + path, {
    method: method ?? (body || form ? "POST" : "GET"),
    headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(background ? { "X-Background": "1" } : {}) },
    body: form ?? (body ? JSON.stringify(body) : undefined),
  });
  const data = r.headers.get("content-type") === "application/octet-stream" ? await r.blob() : await r.json().catch(() => null);
  if (r.ok) return data;
  const error = Object.assign(new Error(data?.error ?? "network"), { status: r.status, data: data ?? {} });
  if (r.status === 401 && path !== "/login") onSignedOut(error.message);
  throw error;
}

export const errorText = (e) => said(e.data?.reason) ?? (has("e." + e.message) ? t("e." + e.message) : t("e.other", { code: e.data?.code ?? e.status ?? e.message }));

export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;        // Windows: animation effects off

let toastTimer;
export const hideToast = () => document.getElementById("toast").classList.remove("on");
export function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("on"), 5000);
}
// Runs an action from a button: no double clicks, and every failure is shown.
export async function act(button, fn) {
  if (button) button.disabled = true;
  try { return await fn(); }
  catch (e) { if (e.status !== 401) toast(errorText(e)); }
  finally { if (button) button.disabled = false; }
}

// h("button", {class, onclick}, "text", child). Text is never treated as markup, so records cannot inject anything.
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "icon") el.prepend(icon(v));
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat().filter((c) => c != null && c !== false));
  return el;
}
export const btn = (text, onclick, { kind = "", ...rest } = {}) => {
  const b = h("button", { type: "button", class: `btn button-sm ${kind}`, ...rest }, text);
  b.addEventListener("click", () => act(b, () => onclick(b)));
  return b;
};
export const field = (label, input, hint) => h("label", { class: "form-field" }, h("span", { class: "caption-1" }, label), input.type === "password" ? secret(label, input) : input, hint && h("span", { class: "caption-2 muted" }, hint));
function secret(label, input) {
  input.setAttribute("aria-label", label);
  const eye = h("button", { type: "button", class: "btn-icon", "aria-label": t("showPassword"), "aria-pressed": "false", icon: "eye", onclick: () => {
    const shown = input.type === "password";
    input.type = shown ? "text" : "password";
    eye.setAttribute("aria-pressed", String(shown));
    eye.replaceChildren(icon(shown ? "hide" : "eye"));
  } });
  return h("span", { class: "secret" }, input, eye);
}
// The mistake is written under the field it is about, and goes away as soon as the officer types there.
let marks = 0;
export function mark(input, text) {
  unmark(input);
  const note = h("span", { class: "field-error caption-2 warn", id: `e${++marks}` }, icon("note"), text);
  input.closest(".form-field")?.append(note);
  input.setAttribute("aria-invalid", "true");
  input.setAttribute("aria-describedby", note.id);
  input.addEventListener("input", () => unmark(input), { once: true });
}
function unmark(input) {
  input.closest(".form-field")?.querySelector(".field-error")?.remove();
  input.removeAttribute("aria-invalid");
  input.removeAttribute("aria-describedby");
}
const problem = ({ validity: v, minLength }) => (v.valueMissing ? t("v.missing") : v.tooShort ? t("v.short", { n: minLength }) : t("v.wrong"));
export const input = (name, attrs = {}) => h("input", { class: "text-input", name, autocomplete: "off", ...attrs });
export const select = (name, options, attrs = {}) => h("select", { name, ...attrs }, options.map(([v, text]) => h("option", { value: v }, text)));
export const fileInput = (name, accept) => {           // the browser's own file button comes in Windows' language
  const text = h("span", {}, t("chooseFile"));
  return h("span", { class: "file-pick" }, h("input", { type: "file", name, accept, required: true, class: "sr-only", onchange: (e) => { text.textContent = e.target.files[0]?.name ?? t("chooseFile"); } }), h("span", { class: "btn button-sm", icon: "file" }, text));
};
export const details = (title, ...content) => h("details", {}, h("summary", { class: "button-sm" }, title), content);
export const values = (form) => Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, typeof v === "string" ? v.trim() : v]));

export function form(fields, submitText, onsubmit, extra = []) {
  const go = h("button", { class: "btn btn-primary button-sm", type: "submit" }, submitText);
  const f = h("form", { class: "form", novalidate: true }, fields, h("div", { class: "form-actions" }, go, extra));
  f.addEventListener("submit", (e) => { e.preventDefault();
    const bad = [...f.elements].filter((x) => x.willValidate && !x.validity.valid);        // the browser's own messages come in Windows' language
    for (const x of f.elements) if (x.willValidate && x.type !== "submit") bad.includes(x) ? mark(x, problem(x)) : unmark(x);
    if (bad.length) { bad.forEach((x) => x.closest("details")?.setAttribute("open", "")); return bad[0].focus(); }
    act(go, () => onsubmit(values(f), f));
  });
  return f;
}
export const table = (heads, rows, caption) => h("div", { class: "table-wrap" }, h("table", {}, caption && h("caption", { class: "sr-only" }, caption),
  h("thead", {}, h("tr", {}, heads.map((x) => h("th", { scope: "col" }, x)))), h("tbody", {}, rows)));
export const tr = (...cells) => h("tr", {}, cells.map((c) => h("td", {}, c ?? "")));

export const rupees = (n) => "₹" + new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(n);
export function when(d, time) {
  if (!d) return "";
  const [date, clock] = d.includes("T") ? d.split("T") : [d, time];
  const [y, m, day] = date.split("-").map(Number);
  const month = new Date(2000, m - 1, 1).toLocaleDateString(lang === "ta" ? "ta-IN" : "en-IN", { month: "short" });
  return `${day} ${month} ${y}` + (clock ? ` ${clock.slice(0, 5)}` : "");
}
export const place = (s) => [s.row_no ?? s.row, s.page].some((x) => x != null)
  ? [s.page != null && t(/\.xls/i.test(s.file ?? s.path) ? "sheet" : "page", { n: s.page }), (s.row_no ?? s.row) != null && t("row", { n: s.row_no ?? s.row })].filter(Boolean).join(", ") : "";
export const fileName = (path) => path.split("/").pop();

// ---------- the record panel ----------
const panel = document.getElementById("record");
let opener;
export function showPanel(title, ...content) {
  if (panel.hidden) opener = document.activeElement;
  const shut = h("button", { type: "button", class: "btn-icon", "aria-label": t("close"), icon: "close", onclick: hidePanel });
  panel.replaceChildren(h("div", { class: "panel-top" }, h("h2", { class: "title-3" }, title), shut), ...content.filter(Boolean));
  panel.hidden = false;
  panel.scrollTop = 0;
}
export function hidePanel() {
  if (panel.hidden) return;
  panel.hidden = true;
  dispatchEvent(new Event("panelclosed"));
  if (opener?.isConnected) opener.focus();
}
addEventListener("keydown", (e) => { if (e.key === "Escape") hidePanel(); });

// One original row: which file, where, its fingerprint, and the untouched text.
export const recordCard = (r) => h("article", { class: "record card" },
  h("p", { class: "body-5" }, r.file ?? r.path), h("p", { class: "caption-2 muted" }, place(r)),
  r.ocr != null && h("p", { class: "caption-2 check-this" }, t("paperOcr", { n: r.ocr })),
  r.changed && h("p", { class: "warn caption-1" }, t("changedFile")),
  h("ul", { class: "raw caption-2" }, r.raw.split(" | ").filter(Boolean).map((c) => h("li", {}, c))),
  r.sha256 && details(t("hash"), h("p", { class: "caption-5 muted hash" }, r.sha256)));

export async function showRecord(s) {
  const q = new URLSearchParams({ file: s.file });
  if ((s.row_no ?? s.row) != null) q.set("row_no", s.row_no ?? s.row);
  if (s.page != null) q.set("page", s.page);
  showPanel(t("record"), recordCard(await api(`/cases/${s.case_id}/row?${q}`)));
}
export const sourceChip = (s) => {
  const c = h("button", { type: "button", class: "chip caption-4", icon: "file", title: s.file }, `${fileName(s.file)}, ${place(s)}`);
  c.addEventListener("click", () => act(c, () => showRecord(s)));
  return c;
};
export function sourceChips(list, shown = 4) {
  const box = h("div", { class: "chips" }, list.slice(0, shown).map(sourceChip));
  if (list.length > shown) {
    const more = btn(`+${list.length - shown}`, () => more.replaceWith(...list.slice(shown).map(sourceChip)), { kind: "btn-quiet", "aria-label": t("more") });
    box.append(more);
  }
  return box;
}
export const empty = (text, ...actions) => h("div", { class: "empty card" }, h("p", {}, text), actions.length > 0 && h("div", { class: "form-actions" }, actions));
// The language button is always the last thing at the top right, on every page.
let onLanguage = () => {};
export const whenLanguage = (fn) => { onLanguage = fn; };
export const languageButton = () => btn(t("otherLanguage"), () => onLanguage(), { kind: "language", icon: "language" });
export const heading = (title, ...actions) => h("header", { class: "view-head" }, h("h1", { class: "heading-6" }, title), h("div", { class: "view-actions" }, actions), languageButton());
export function tabs(names, onpick, current = 0) {
  const bs = names.map((n, i) => h("button", { type: "button", class: "seg button-sm", "aria-pressed": String(i === current), onclick: () => { bs.forEach((b, j) => b.setAttribute("aria-pressed", String(i === j))); onpick(i); } }, n));
  return h("div", { class: "segments", role: "group" }, bs);
}
