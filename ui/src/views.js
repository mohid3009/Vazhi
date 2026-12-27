// Cases, files, chat, shared records, documents, and the administrator's screens.
import { act, api, btn, details, empty, errorText, field, fileInput, form, h, heading, hidePanel, input, inWindow, mark, recordCard, select, showPanel, sourceChips, table, tabs, toast, tr, when } from "./api.js";
import { icon } from "./icons.js";
import { NO_FILTER, pickCases } from "./casefilter.js";
import { has, lang, said, t } from "./strings.js";
import { voiceButton } from "./voice.js";

const TYPES = ["CDR", "IPDR", "CAF", "Bank Statement"];
const size = (n) => (n < 1024 ? t("u.B", { n }) : n < 1048576 ? t("u.KB", { n: Math.round(n / 1024) }) : t("u.MB", { n: (n / 1048576).toFixed(1) }));

function folderForm(submitText, onsubmit) {
  const path = input("path", { required: true, placeholder: "D:\\101-2026" });
  const f = form([field(t("folderPath"), path)], submitText, onsubmit);
  if (inWindow) f.querySelector(".form-actions").prepend(btn(t("browse"), async () => { path.value = (await inWindow.invoke("pick_folder")) ?? path.value; }, { icon: "folder" }));
  return f;
}

// ---------- sharing a case with another computer ----------
const secret = (name, attrs = {}) => input(name, { type: "password", required: true, minlength: "10", maxlength: "200", autocomplete: "new-password", ...attrs });

export function shareCase(app) {
  showPanel(t("shareCase"), h("p", { class: "muted" }, t("shareText")), form([
    field(t("sharePassword"), secret("password"), t("passwordHint")), field(t("repeatPassword"), secret("again")), h("p", { class: "caption-2 check-this" }, t("shareWarn")),
  ], t("shareSave"), async (v) => {
    if (v.password !== v.again) { const again = document.querySelector("#record [name=again]"); mark(again, t("e.passwords_differ")); return again.focus(); }
    const file = await api(`/cases/${app.case.id}/share`, { body: { password: v.password } });
    const url = URL.createObjectURL(file);
    h("a", { href: url, download: `${app.case.crime_no.replace(/[^A-Za-z0-9-]+/g, "-")}.casefile` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    hidePanel();
    toast(t("shareDone"));
  }));
  document.querySelector("#record input").focus();
}

function receiveCase(app) {
  showPanel(t("receiveCase"), h("p", { class: "muted" }, t("receiveText")), form([
    field(t("file"), fileInput("file", ".casefile")), field(t("password"), secret("password", { minlength: null, autocomplete: "off" })),
  ], t("addCase"), async (_v, f) => { const c = await api("/case-import", { form: new FormData(f) }); await app.openCase(c.id); }));
}

// ---------- cases ----------
const caseCard = (c, app) => h("li", {}, h("button", { type: "button", class: "case card", onclick: (e) => act(e.currentTarget, () => app.openCase(c.id)) },
  h("span", { class: "case-top" }, h("span", { class: "heading-6" }, c.crime_no), h("span", { class: `tag s-${c.status}` }, t(c.status))),
  h("span", { class: "muted" }, `${c.station}, ${c.district}`), c.description && h("span", { class: "case-text", title: c.description }, c.description),
  h("span", { class: "case-facts caption-2 muted" }, h("span", {}, `${t("incidentDate")}: ${when(c.incident_date)}`), h("span", {}, c.files ? t("filesIn", { n: c.files }) : t("noFilesIn")), h("span", {}, `${t("activity")}: ${when(c.last_activity)}`))));

export async function casesView(main, app) {
  const cases = await api("/cases");
  const add = btn(t("newCase"), () => {
    showPanel(t("newCase"), form([
      field(t("crimeNo"), input("crime_no", { required: true, maxlength: "60" })), field(t("incidentDate"), input("incident_date", { type: "date", required: true })),
      field(t("station"), input("station", { required: true })), field(t("district"), input("district", { required: true })),
      field(t("description"), h("textarea", { name: "description", rows: "4", class: "text-input" })),
    ], t("create"), async (v) => { const c = await api("/cases", { body: v }); await app.openCase(c.id); }));
    document.querySelector("#record input").focus();
  }, { kind: "btn-primary", icon: "plus" });
  const head = heading(t("cases"), btn(t("receiveCase"), () => receiveCase(app), { icon: "receive" }), add);
  if (!cases.length) return main.replaceChildren(head, h("div", { class: "scroll" }, empty(t("noCases"))));

  const stations = [...new Set(cases.map((c) => c.station))].sort((a, b) => a.localeCompare(b)), STATUS = ["", "open", "closed"];
  const f = app.caseFilter ??= { ...NO_FILTER };          // kept while a case is open, forgotten at sign-out
  if (!stations.includes(f.station)) f.station = "";
  const list = h("ul", { class: "case-list" }), count = h("p", { class: "caption-2 muted", role: "status" }), none = empty(t("noMatches"), btn(t("clearFilters"), () => { app.caseFilter = null; return casesView(main, app); }));
  const draw = () => {
    const left = pickCases(cases, f);
    list.replaceChildren(...left.map((c) => caseCard(c, app)));
    count.textContent = t("casesShown", { n: left.length, all: cases.length });
    none.hidden = left.length > 0;
  };
  const pick = (name, label, options) => { const s = select(name, options, { "aria-label": label, onchange: (e) => { f[name] = e.target.value; draw(); } }); s.value = f[name]; return s; };
  const find = input("text", { type: "search", placeholder: t("findCase"), "aria-label": t("findCase"), oninput: (e) => { f.text = e.target.value; draw(); } });
  find.value = f.text;
  main.replaceChildren(head, h("div", { class: "case-filters", role: "search" }, find,
    tabs(STATUS.map((x) => t(x || "allCases")), (i) => { f.status = STATUS[i]; draw(); }, STATUS.indexOf(f.status)),
    stations.length > 1 && pick("station", t("station"), [["", t("allStations")], ...stations.map((x) => [x, x])]),
    pick("order", t("orderBy"), ["activity", "newest", "oldest"].map((x) => [x, t("order." + x)])), count), h("div", { class: "scroll" }, list, none));
  draw();
}

// ---------- files ----------
export async function filesView(main, app) {
  const base = `/cases/${app.case.id}`;
  if (!app.case.folder) {
    return main.replaceChildren(heading(t("chooseFolder")), h("div", { class: "scroll" }, h("p", { class: "lead" }, t("folderText")),
      folderForm(t("useFolder"), async (v) => { await api(`${base}/folder`, { body: v }); app.case = { ...app.case, folder: v.path }; app.go("files"); })));
  }
  let gone = false;
  app.onLeave(() => { gone = true; });
  const body = h("div", { class: "scroll" });
  const go = btn("", async () => {
    const chosen = [...body.querySelectorAll("tr[data-id]")].filter((r) => r.querySelector("input:checked")).map((r) => ({ id: +r.dataset.id, record_type: r.querySelector("select").value }));
    await api(`${base}/import`, { body: chosen });
    await load();
  }, { kind: "btn-primary" });
  const tally = () => { const n = body.querySelectorAll("input:checked").length; go.textContent = t("importSelected", { n }); go.hidden = !n; };
  const change = h("button", { type: "button", class: "btn button-sm" }, t(app.case.status === "open" ? "closeCase" : "reopenCase"));
  change.addEventListener("click", () => act(change, async () => {
    const status = app.case.status === "open" ? "closed" : "open";
    await api(base, { method: "PATCH", body: { status } });
    app.case.status = status;
    app.go("files");
  }));

  function row(f) {
    const can = ["ready", "failed"].includes(f.status);
    const type = select("type", TYPES.map((x) => [x, t("r." + x)]), { "aria-label": `${t("recordType")}: ${f.name}`, disabled: !(can || f.status === "imported") });
    if (can && !TYPES.includes(f.record_type)) type.prepend(h("option", { value: "" }, t("r.Other")));
    type.value = TYPES.includes(f.record_type) ? f.record_type : "";
    const box = h("input", { type: "checkbox", "aria-label": f.name, disabled: !(can || f.status === "imported"), checked: f.status === "ready" && TYPES.includes(f.record_type) });
    const usable = () => { if (!type.value) { box.checked = false; box.disabled = true; } else if (can || f.status === "imported") box.disabled = false; };
    usable();
    type.addEventListener("change", () => { usable(); box.checked = !!type.value; tally(); });
    box.addEventListener("change", tally);
    const busy = f.status === "reading";
    const bad = [!busy && f.reason, f.changed && t("changedFile")].filter(Boolean);        // red is only for what went wrong
    const line = (kind) => (n) => h("span", { class: `file-note caption-2 ${kind}` }, icon("note"), said(n));
    return h("tr", { "data-id": String(f.id) }, h("td", {}, box), h("td", {}, h("span", { class: "body-5" }, f.path), busy && f.reason && h("span", { class: "caption-2 muted" }, said(f.reason)), f.ocr != null && h("span", { class: "caption-2 muted" }, t("paperOcr", { n: f.ocr })), bad.map(line("warn")), f.warnings.map(line("check-this")),
      details(t("details"), h("p", { class: "caption-2 muted hash" }, `${said(f.kind)}, ${size(f.size)}`), h("p", { class: "caption-2 muted hash" }, `${t("fingerprint")}: ${f.sha256}`))),
      h("td", {}, can || f.status === "imported" ? type : said(f.record_type)),
      h("td", {}, h("span", { class: `tag s-${f.status.replace(" ", "-")}` }, t("s." + f.status)), paper(f)), h("td", { class: "num" }, f.status === "imported" ? f.rows_read.toLocaleString("en-IN") : ""),
      h("td", { class: "num" }, f.rows_rejected ? btn(String(f.rows_rejected), () => rejected(f), { kind: "btn-quiet" }) : f.status === "imported" ? "0" : ""));
  }
  // A scanned paper is read only when the officer asks, and doubtful text is checked before it is used.
  const paper = (f) => (f.status === "needs OCR" ? btn(t("paperRead"), async () => { await api(`${base}/files/${f.id}/ocr`, { method: "POST" }); await load(); }, { "aria-label": `${t("paperRead")}: ${f.name}` })
    : f.ocr != null && !["queued", "importing"].includes(f.status) && btn(t(f.status === "check" ? "paperCheck" : "paperSee"), () => app.go("paper", { file: f.id }), { kind: f.status === "check" ? "" : "btn-quiet", "aria-label": `${t("paperCheck")}: ${f.name}` }));
  async function rejected(f) {
    const rows = await api(`${base}/files/${f.id}/rejected`);
    showPanel(t("rejectedTitle"), h("p", { class: "muted" }, f.path), ...rows.map((r) => h("div", { class: "card record" }, h("p", { class: "body-5" }, said(r.reason)), recordCard({ ...r, file: f.name }))));
  }
  // Only rows that changed are drawn again, so what the officer is choosing in the others is never lost.
  let shown = new Map(), next;
  async function load(background = false) {
    const files = await api(`${base}/files`, { background });
    if (gone) return;
    const old = shown;
    shown = new Map(files.map((f) => { const text = JSON.stringify(f), had = old.get(f.id); return [f.id, had?.text === text ? had : { text, el: row(f) }]; }));
    if (old.size && files.every((f) => old.has(f.id))) for (const [id, r] of shown) { if (r !== old.get(id)) { r.el.classList.add("changed"); old.get(id).el.replaceWith(r.el); } }
    else body.replaceChildren(h("p", { class: "lead" }, t("importHint")), table(["", t("file"), t("recordType"), t("status"), t("rows"), t("rejected")], [...shown.values()].map((r) => r.el), t("files")), h("div", { class: "page-end" }, change));
    tally();
    clearTimeout(next);
    if (files.some((f) => ["queued", "importing", "to read", "reading"].includes(f.status))) next = setTimeout(() => !gone && act(null, () => load(true)), 1000);
  }
  main.replaceChildren(heading(t("files"), btn(t("rescan"), async () => { await api(`${base}/scan`, { method: "POST" }); await load(); }), go), h("p", { class: "view-sub muted" }, app.case.folder), body);
  await load();
}

// ---------- chat ----------
const ICON = { case_summary: "file", next_steps: "audit", money_trail: "trail", call_patterns: "phone", calls_near_payments: "clock", connections: "graph" };
const BUTTONS = Object.keys(ICON);
const FOLLOW = { money_trail: ["openTrail", "trail"], find_transactions: ["openTrail", "trail"], connections: ["openGraph", "graph"], draft_document: ["openDocs", "documents"], document_made: ["seeDocs", "documents"], number_profile: ["openGraph", "graph"] };

// "• " lines become a list and amounts stand out. A long list shows its first lines and says how many more there are.
const strong = (text) => text.split(/(₹\d+(?:,\d+)*(?:\.\d+)?)/).map((x, i) => (i % 2 ? h("strong", {}, x) : x));
export function answerText(text, shown = 8) {
  const box = h("div", { class: "answer" });
  let list = null;
  for (const line of text.split("\n")) {
    if (!line.startsWith("• ")) { list = null; box.append(h("p", {}, strong(line))); continue; }
    if (!list) box.append(list = h("ul", {}));
    list.append(h("li", {}, strong(line.slice(2))));
  }
  for (const ul of box.querySelectorAll("ul")) {
    const rest = [...ul.children].slice(shown);
    if (rest.length < 3) continue;
    rest.forEach((li) => { li.hidden = true; });
    const more = btn(t("moreLines", { n: rest.length }), () => { rest.forEach((li) => { li.hidden = false; }); more.remove(); }, { kind: "btn-quiet" });
    ul.after(more);
  }
  return box;
}

export async function askView(main, app) {
  const base = `/cases/${app.case.id}`;
  const log = h("div", { class: "log", role: "log", "aria-live": "polite" });
  // A new reply is in the language of the question. Saved ones follow the view.
  const bubble = (m, fresh = false) => {
    const other = !fresh && m.other?.lang === lang;
    if (m.role === "officer") return h("div", { class: `msg mine${fresh ? " fresh" : ""}` }, BUTTONS.includes(m.text) ? t("t." + m.text) : m.text);
    const next = FOLLOW[m.tool];
    return h("div", { class: `msg card${fresh ? " fresh" : ""}` }, answerText(other ? m.other.text : m.text), (other ? m.other.label : m.label) && h("p", { class: "tag" }, other ? m.other.label : m.label),
      m.sources.length > 0 && h("div", {}, h("p", { class: "caption-2 muted" }, t("sources", { n: m.sources.length >= 100 ? "100+" : m.sources.length })), sourceChips(m.sources), m.sources.some((s) => s.ocr != null) && h("p", { class: "file-note caption-2 check-this" }, icon("note"), t("paperAnswer", { n: Math.min(...m.sources.filter((s) => s.ocr != null).map((s) => s.ocr)) }))),
      next && !m.document && (m.sources.length > 0 || next[1] === "documents") && btn(t(next[0]), () => app.go(next[1], next[1] === "trail" ? { record: m.sources[0] } : {})));        // the first source is the payment the answer starts with
  };
  // The form for a document asked for in the chat. When the records answer everything, it is made at once.
  async function documentCard(plan) {
    const [templates, g] = await Promise.all([api("/templates"), api(`${base}/graph`)]);
    const { form: f, show } = documentForm(base, templates, g, async (made) => {
      const text = (await api(`${base}/messages`)).at(-1);
      card.replaceWith(h("div", { class: "msg card fresh" }, answerText(text.text), h("div", { class: "form-actions" }, made.map((d) => downloads(base, d)), btn(t("seeDocs"), () => app.go("documents")))));
      log.scrollTop = log.scrollHeight;
    }, plan);
    const card = h("div", { class: "msg card fresh" }, f);
    put(card);
    await show();
    log.scrollTop = card.offsetTop - log.offsetTop;
    if (plan.ready) f.requestSubmit(); else f.querySelector("[name^='f:']")?.focus({ preventScroll: true });
  }
  const put = (...ms) => { log.querySelector(".empty")?.remove(); log.append(...ms); log.scrollTop = log.scrollHeight; };
  // The question goes to the top, so a long answer is read from its start.
  const toQuestion = (el) => { if (el) log.scrollTop = el.offsetTop - log.offsetTop - 16; };
  async function send(shown, path, body) {
    const mine = bubble({ role: "officer", text: shown }, true), wait = h("div", { class: "msg card muted busy fresh" }, t("working"));
    put(mine, wait);
    try {
      const [, answer] = await api(base + path, { body });
      wait.replaceWith(bubble(answer, true));
      toQuestion(mine);
      if (answer.document) await documentCard(answer.document);
    } catch (e) { wait.replaceWith(h("div", { class: "msg card warn" }, errorText(e))); throw e; }
  }
  const box = h("input", { name: "text", class: "text-input", maxlength: "500", placeholder: t("askPlaceholder"), "aria-label": t("askPlaceholder"), autocomplete: "off" });
  const go = h("button", { class: "btn btn-primary button-sm", type: "submit" }, t("send"));
  // Not in Tamil: 43% of the words came out wrong (docs/MODEL.md, Speech).
  const voice = app.speech && lang === "en" && navigator.mediaDevices ? voiceButton(base, box, app) : null;
  const composer = h("form", { class: "composer" }, box, voice?.button, go);
  composer.addEventListener("submit", (e) => { e.preventDefault(); const text = box.value.trim(); if (!text) return; box.value = ""; voice?.clear(); act(go, () => send(text, "/ask", { text, lang })).then(() => { if (!log.contains(document.activeElement)) box.focus(); }); });
  main.replaceChildren(heading(t("ask")), log, h("div", { class: "ask-foot" }, composer, voice?.note, h("div", { class: "quick" }, BUTTONS.map((b) => btn(t("t." + b), () => send(b, "/press", { tool: b, lang }), { icon: ICON[b], kind: `q-${b}` })))));
  const old = await api(`${base}/messages`);
  // Very long chats come in parts of 500, the latest first.
  const earlier = (first) => { const more = btn(t("earlierChat"), async () => {
    const part = await api(`${base}/messages?before=${first.id}`), down = log.scrollHeight - log.scrollTop;
    more.replaceWith(...(part.length === 500 ? [earlier(part[0])] : []), ...part.map((m) => bubble(m)));
    log.scrollTop = log.scrollHeight - down;
  }, { kind: "btn-quiet" }); return more; };
  if (old.length === 500) log.append(earlier(old[0]));
  if (old.length) { put(...old.map((m) => bubble(m))); toQuestion([...log.querySelectorAll(".mine")].at(-1)); } else log.append(empty(t("askEmpty")));
  box.focus();
}

// ---------- shared with other cases ----------
export async function matchesView(main, app) {
  const found = await api(`/cases/${app.case.id}/matches`);
  main.replaceChildren(heading(t("matches")), h("p", { class: "view-sub muted" }, t("matchesHint")), h("div", { class: "scroll" }, found.length ? found.map((m) => h("section", { class: "match" },
    h("h2", { class: "title-3" }, `${t("k." + m.kind)}: ${m.value}`), m.verify && h("span", { class: "tag" }, t("verify")),
    h("div", { class: "two" }, h("div", {}, h("h3", { class: "caption-1 muted" }, t("thisCase")), m.here.map(recordCard)), h("div", {}, h("h3", { class: "caption-1 muted" }, t("thatCase", { no: m.crime_no })), m.there.map(recordCard))))) : empty(t("matchesNone"))));
}

// ---------- documents ----------
const named = (x) => (!x.mine && has("tpl." + x.filename) ? t("tpl." + x.filename) : x.name);
const downloads = (base, d) => h("a", { class: "btn button-sm", href: `/api${base}/documents/${d.id}`, download: "" }, `${t("download")}: ${t("fmt." + d.format)}`);

// `given` is what the officer already said in the chat: { template_id, subject, values, lang }.
function documentForm(base, templates, g, done, given = {}) {
  const template = select("template_id", [...templates].sort((a, b) => (b.lang === lang) - (a.lang === lang)).map((x) => [String(x.id), named(x)]));
  const items = g.nodes.filter((n) => ["phone", "account"].includes(n.kind) && !n.service).slice(0, 1000).map((n) => [n.id, `${n.label}${n.name ? ` ${n.name}` : ""}`]);
  const asked = given.subject ? `${given.subject.kind}:${given.subject.value}` : "";
  if (asked && !items.some(([id]) => id === asked)) items.unshift([asked, given.subject.value]);
  const about = select("subject", [["", t("wholeCaseOption")], ...items]);
  if (given.template_id) template.value = String(given.template_id);
  about.value = asked;
  const title = input("title", { maxlength: "80" });
  const area = h("div", { class: "form" });
  const body = () => ({ template_id: +template.value, title: title.value.trim() || named(templates.find((x) => String(x.id) === template.value)), subject: about.value ? { kind: about.value.split(":")[0], value: about.value.slice(about.value.indexOf(":") + 1) } : null });
  let latest = 0;
  async function show() {
    const mine = ++latest, save = f.querySelector("[type=submit]");
    save.disabled = true;           // until the details of the newly chosen subject are here
    area.replaceChildren();
    let fields;
    try { fields = await api(`${base}/documents/fields`, { body: { ...body(), values: given.values ?? {} } }); }
    finally { if (mine === latest) save.disabled = false; }
    if (mine !== latest) return;    // another subject was chosen meanwhile
    const one = ([k, v]) => field((has("f." + k) ? t("f." + k) : k.replaceAll("_", " ")) + (v ? "" : " *"), v.length > 60 || v.includes("\n") ? h("textarea", { name: "f:" + k, rows: "5", class: "text-input", required: true }, v) : input("f:" + k, { value: v, required: true }));
    const all = Object.entries(fields), empty = all.filter(([, v]) => !v), filled = all.filter(([, v]) => v);
    area.replaceChildren(...empty.map(one), ...(filled.length ? [details(t("filledIn", { n: filled.length }), filled.map(one))] : []));
  }
  const f = form([field(t("template"), template), field(t("about"), about), field(t("title"), title), h("p", { class: "caption-2 muted" }, t("fieldsHint")), area], t("create"), async (v) => {
    const values = Object.fromEntries(Object.entries(v).filter(([k]) => k.startsWith("f:")).map(([k, x]) => [k.slice(2), x]));
    await done(await api(`${base}/documents`, { body: { ...body(), values, chat: given.lang ?? null } }));
  });
  template.addEventListener("change", () => act(null, show));
  about.addEventListener("change", () => act(null, show));
  return { form: f, show };
}

export async function documentsView(main, app) {
  const base = `/cases/${app.case.id}`;
  const [docs, templates, g] = await Promise.all([api(`${base}/documents`), api("/templates"), api(`${base}/graph`)]);
  const create = btn(t("newDocument"), () => newDocument(), { kind: "btn-primary", icon: "plus" });
  const add = btn(t("addTemplate"), () => showPanel(t("addTemplate"), h("p", { class: "muted" }, t("templateHint")), form([
    field(t("name"), input("name", { required: true, maxlength: "80" })), field(t("kind"), select("kind", ["letter", "report", "email"].map((k) => [k, t("d." + k)]))),
    field(t("language"), select("lang", [["en", t("langEn")], ["ta", t("langTa")]])), field(t("file"), fileInput("file", ".docx,.txt")),
  ], t("save"), async (_v, f) => { await api("/templates", { form: new FormData(f) }); app.go("documents"); })));

  const newDocument = () => { const { form: f, show } = documentForm(base, templates, g, async () => app.go("documents")); showPanel(t("newDocument"), f); return show(); };
  main.replaceChildren(heading(t("documents"), add, create), h("p", { class: "view-sub muted" }, t("neverSent")), h("div", { class: "scroll" }, docs.length ? table([t("title"), t("kind"), t("version"), t("author"), t("created"), ""], docs.map((d) =>
    tr(d.title, t("d." + d.kind), String(d.version), d.author, when(d.at), downloads(base, d))), t("documents")) : empty(t("noDocuments"), btn(t("newDocument"), newDocument, { icon: "plus" }))));
}

// ---------- administrator ----------
export async function usersView(main, app) {
  const users = await api("/users");
  const add = btn(t("addOfficer"), () => showPanel(t("addOfficer"), form([field(t("username"), input("username", { required: true, pattern: "[A-Za-z0-9_.\\-]{3,40}" })), field(t("fullName"), input("full_name")),
    field(t("password"), input("password", { type: "password", required: true, minlength: "10", maxlength: "72", autocomplete: "new-password" }), t("passwordHint")), field(t("role"), select("role", [["IO", t("IO")], ["ADMIN", t("ADMIN")]]))],
  t("create"), async (v) => { await api("/users", { body: v }); app.go("users"); })), { kind: "btn-primary", icon: "plus" });
  const reset = (u) => showPanel(`${t("newPassword")}: ${u.username}`, form([field(t("newPassword"), input("password", { type: "password", required: true, minlength: "10", maxlength: "72", autocomplete: "new-password" }), t("passwordHint"))],
    t("save"), async (v) => { await api(`/users/${u.id}`, { method: "PATCH", body: v }); app.go("users"); }));
  main.replaceChildren(heading(t("officers"), add), h("div", { class: "scroll" }, table([t("username"), t("fullName"), t("role"), t("active"), ""], users.map((u) => tr(u.username, u.full_name, t(u.role), h("span", { class: `tag s-${u.active ? "open" : "closed"}` }, t(u.active ? "active" : "notActive")),
    h("span", { class: "chips" }, btn(t("newPassword"), () => reset(u), { kind: "btn-quiet" }), btn(t(u.active ? "turnOff" : "turnOn"), async () => { await api(`/users/${u.id}`, { method: "PATCH", body: { active: !u.active } }); app.go("users"); }, { kind: "btn-quiet" })))), t("officers"))));
}

export async function auditView(main) {
  const rows = h("tbody");
  const more = btn(t("more"), load);
  let before = "";
  async function load() {
    const found = await api("/audit" + before);
    rows.append(...found.map((r) => tr(...[when(r.at), r.username, r.computer].map((x) => h("span", { class: "one-line" }, x)), said(r.action), r.crime_no, h("span", { class: "clip", title: r.files }, r.files), h("span", { class: "clip", title: r.model }, r.model))));
    before = `?before=${found.at(-1)?.id}`;
    more.hidden = found.length < 200;
  }
  const wrap = table([t("time"), t("user"), t("computer"), t("action"), t("caseWord"), t("files"), t("modelWord")], [], t("audit"));
  wrap.querySelector("tbody").replaceWith(rows);
  main.replaceChildren(heading(t("audit"), h("a", { class: "btn button-sm", href: "/api/audit.csv", download: "" }, t("exportCsv"))), h("div", { class: "scroll" }, wrap, more));
  await load();
}

export async function settingsView(main) {
  const s = await api("/settings");
  const one = (k) => field(t(k), input(k, { type: "number", value: String(s[k]), required: true }));
  main.replaceChildren(heading(t("settings")), h("div", { class: "scroll" }, form([one("lock_minutes"), details(t("options"), ...Object.keys(s).filter((k) => k !== "lock_minutes").map(one))], t("save"),
    async (v) => { await api("/settings", { method: "PUT", body: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, +x])) }); toast(t("saved")); })));
}

export async function modelView(main, app) {
  const models = await api("/models");
  main.replaceChildren(heading(t("model"), h("a", { class: "btn button-sm", href: "/api/anonymous-export", download: "" }, t("anonymous"))), h("p", { class: "view-sub muted" }, t("anonymousHint")), h("div", { class: "scroll" },
    table([t("modelWord"), t("version"), t("licence"), ""], models.map((m) => tr([m.name, details(t("fingerprint"), h("p", { class: "hash caption-2 muted" }, m.sha256))], m.version, m.licence,
      m.in_use ? h("span", { class: "tag s-open" }, t("inUse")) : m.installed ? btn(t("use"), async () => { await api("/models", { method: "PUT", body: { id: m.id } }); app.go("model"); }) : t("notInstalled"))), t("model")),
    h("h2", { class: "title-3" }, t("installModel")), h("p", { class: "muted" }, t("installHint")), folderForm(t("installModel"), async (v) => { await api("/models", { body: v }); app.go("model"); })));
}
