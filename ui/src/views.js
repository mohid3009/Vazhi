// Cases, files, chat, shared records, documents, and the administrator's screens.
import { act, api, btn, errorText, field, form, h, heading, input, recordCard, select, showPanel, sourceChips, table, toast, tr, when } from "./api.js";
import { lang, t } from "./strings.js";

const TYPES = ["CDR", "IPDR", "CAF", "Bank Statement"];
const empty = (text) => h("p", { class: "empty muted" }, text);
const pickFolder = () => window.pywebview?.api?.pick_folder?.();

function folderForm(submitText, onsubmit) {
  const path = input("path", { required: true, placeholder: "D:\\Cases\\101-2026" });
  const f = form([field(t("folderPath"), path)], submitText, onsubmit);
  if (window.pywebview?.api) f.querySelector(".form-actions").prepend(btn(t("browse"), async () => { path.value = (await pickFolder()) ?? path.value; }, { icon: "folder" }));
  return f;
}

// ---------- cases ----------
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
  main.replaceChildren(heading(t("cases"), add), h("div", { class: "scroll" }, cases.length ? h("ul", { class: "case-list" }, cases.map((c) => h("li", {},
    h("button", { type: "button", class: "case card", onclick: (e) => act(e.currentTarget, () => app.openCase(c.id)) },
      h("span", { class: "title-2" }, c.crime_no), h("span", { class: "muted" }, `${c.station}, ${c.district}`), h("span", {}, c.description),
      h("span", { class: "caption-2 muted" }, `${t(c.status)}. ${t("activity")}: ${when(c.last_activity)}`))))) : empty(t("noCases"))));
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
    const type = select("type", TYPES.map((x) => [x, x]), { "aria-label": `${t("recordType")}: ${f.name}`, disabled: !(can || f.status === "imported") });
    if (can && !TYPES.includes(f.record_type)) type.prepend(h("option", { value: "" }, "Other"));
    type.value = TYPES.includes(f.record_type) ? f.record_type : "";
    const box = h("input", { type: "checkbox", "aria-label": f.name, disabled: !(can || f.status === "imported"), checked: f.status === "ready" && TYPES.includes(f.record_type) });
    const usable = () => { if (!type.value) { box.checked = false; box.disabled = true; } else if (can || f.status === "imported") box.disabled = false; };
    usable();
    type.addEventListener("change", () => { usable(); box.checked = !!type.value; tally(); });
    box.addEventListener("change", tally);
    const notes = [f.reason, ...f.warnings, f.changed && t("changedFile")].filter(Boolean);
    return h("tr", { "data-id": String(f.id) }, h("td", {}, box), h("td", {}, h("span", { class: "body-5" }, f.path), h("span", { class: "caption-5 muted hash", title: f.sha256 }, `${f.kind}. SHA-256 ${f.sha256.slice(0, 16)}…`), notes.map((n) => h("span", { class: "caption-2 warn" }, n))),
      h("td", {}, can || f.status === "imported" ? type : f.record_type), h("td", {}, f.size < 1024 ? `${f.size} B` : f.size < 1048576 ? `${Math.round(f.size / 1024)} KB` : `${(f.size / 1048576).toFixed(1)} MB`),
      h("td", {}, h("span", { class: `tag s-${f.status.replace(" ", "-")}` }, t("s." + f.status))), h("td", { class: "num" }, f.status === "imported" ? f.rows_read.toLocaleString("en-IN") : ""),
      h("td", { class: "num" }, f.rows_rejected ? btn(String(f.rows_rejected), () => rejected(f), { kind: "btn-quiet" }) : f.status === "imported" ? "0" : ""));
  }
  async function rejected(f) {
    const rows = await api(`${base}/files/${f.id}/rejected`);
    showPanel(t("rejectedTitle"), h("p", { class: "muted" }, f.path), ...rows.map((r) => h("div", { class: "card record" }, h("p", { class: "body-5" }, r.reason), recordCard({ ...r, file: f.name }))));
  }
  // Only rows that changed are drawn again, so what the officer is choosing in the others is never lost.
  let shown = new Map(), next;
  async function load(background = false) {
    const files = await api(`${base}/files`, { background });
    if (gone) return;
    const old = shown;
    shown = new Map(files.map((f) => { const text = JSON.stringify(f), had = old.get(f.id); return [f.id, had?.text === text ? had : { text, el: row(f) }]; }));
    if (old.size && files.every((f) => old.has(f.id))) for (const [id, r] of shown) { if (r !== old.get(id)) old.get(id).el.replaceWith(r.el); }
    else body.replaceChildren(h("p", { class: "lead" }, t("importHint")), table(["", t("file"), t("recordType"), t("size"), t("status"), t("rows"), t("rejected")], [...shown.values()].map((r) => r.el), t("files")));
    tally();
    clearTimeout(next);
    if (files.some((f) => ["queued", "importing"].includes(f.status))) next = setTimeout(() => !gone && act(null, () => load(true)), 1000);
  }
  main.replaceChildren(heading(t("files"), change, btn(t("rescan"), async () => { await api(`${base}/scan`, { method: "POST" }); await load(); }), go), h("p", { class: "view-sub muted" }, app.case.folder), body);
  await load();
}

// ---------- chat ----------
const BUTTONS = ["case_summary", "next_steps", "money_trail", "call_patterns", "calls_near_payments", "connections"];
const FOLLOW = { money_trail: ["openTrail", "trail"], find_transactions: ["openTrail", "trail"], connections: ["openGraph", "graph"], draft_document: ["openDocs", "documents"], number_profile: ["openGraph", "graph"] };

export async function askView(main, app) {
  const base = `/cases/${app.case.id}`;
  const log = h("div", { class: "log", role: "log", "aria-live": "polite" });
  const bubble = (m) => {
    if (m.role === "officer") return h("div", { class: "msg mine" }, BUTTONS.includes(m.text) ? t("t." + m.text) : m.text);
    const next = FOLLOW[m.tool];
    return h("div", { class: "msg card" }, h("p", { class: "answer" }, m.text), m.label && h("p", { class: "tag" }, m.label),
      m.sources.length > 0 && h("div", {}, h("p", { class: "caption-2 muted" }, t("sources", { n: m.sources.length >= 100 ? "100+" : m.sources.length })), sourceChips(m.sources)),
      next && btn(t(next[0]), () => app.go(next[1], next[1] === "trail" && m.sources.length ? { record: m.sources[0] } : {})));        // the first source is the payment the answer starts with
  };
  const put = (...ms) => { log.querySelector(".empty")?.remove(); log.append(...ms); log.scrollTop = log.scrollHeight; };
  async function send(shown, path, body) {
    const mine = bubble({ role: "officer", text: shown }), wait = h("div", { class: "msg card muted" }, t("working"));
    put(mine, wait);
    try {
      const [, answer] = await api(base + path, { body });
      wait.replaceWith(bubble(answer));
      log.scrollTop = log.scrollHeight;
    } catch (e) { wait.replaceWith(h("div", { class: "msg card warn" }, errorText(e))); throw e; }
  }
  const box = h("input", { name: "text", class: "text-input", required: true, maxlength: "500", placeholder: t("askPlaceholder"), "aria-label": t("askPlaceholder"), autocomplete: "off" });
  const go = h("button", { class: "btn btn-primary button-sm", type: "submit" }, t("ask"));
  const composer = h("form", { class: "composer" }, box, go);
  composer.addEventListener("submit", (e) => { e.preventDefault(); const text = box.value.trim(); if (!text) return; box.value = ""; act(go, () => send(text, "/ask", { text })).then(() => box.focus()); });
  main.replaceChildren(heading(t("ask")), log, h("div", { class: "ask-foot" }, h("div", { class: "chips" }, BUTTONS.map((b) => btn(t("t." + b), () => send(b, "/press", { tool: b, lang })))), composer));
  const old = await api(`${base}/messages`);
  if (old.length) put(...old.map(bubble)); else log.append(empty(t("askEmpty")));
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
export async function documentsView(main, app) {
  const base = `/cases/${app.case.id}`;
  const [docs, templates, g] = await Promise.all([api(`${base}/documents`), api("/templates"), api(`${base}/graph`)]);
  const create = btn(t("newDocument"), () => newDocument(), { kind: "btn-primary", icon: "plus" });
  const add = btn(t("addTemplate"), () => showPanel(t("addTemplate"), h("p", { class: "muted" }, t("templateHint")), form([
    field(t("name"), input("name", { required: true, maxlength: "80" })), field(t("kind"), select("kind", ["letter", "report", "email"].map((k) => [k, t("d." + k)]))),
    field(t("language"), select("lang", [["en", "English"], ["ta", "தமிழ்"]])), field(t("file"), h("input", { type: "file", name: "file", accept: ".docx,.txt", required: true })),
  ], t("save"), async (_v, f) => { await api("/templates", { form: new FormData(f) }); app.go("documents"); })));

  function newDocument() {
    const template = select("template_id", templates.map((x) => [String(x.id), `${x.name} (${t("d." + x.kind)})`]));
    const items = g.nodes.filter((n) => ["phone", "account"].includes(n.kind) && !n.service).slice(0, 1000);
    const about = select("subject", [["", t("wholeCaseOption")], ...items.map((n) => [n.id, `${n.label}${n.name ? ` ${n.name}` : ""}`])]);
    const title = input("title", { maxlength: "80" });
    const area = h("div", { class: "form" });
    const body = () => ({ template_id: +template.value, title: title.value.trim(), subject: about.value ? { kind: about.value.split(":")[0], value: about.value.slice(about.value.indexOf(":") + 1) } : null });
    let latest = 0;
    async function show() {
      const mine = ++latest, save = f.querySelector("[type=submit]");
      save.disabled = true;           // until the details of the newly chosen subject are here
      area.replaceChildren();
      let fields;
      try { fields = await api(`${base}/documents/fields`, { body: { ...body(), values: {} } }); }
      finally { if (mine === latest) save.disabled = false; }
      if (mine !== latest) return;    // another subject was chosen meanwhile
      area.replaceChildren(...Object.entries(fields).map(([k, v]) => field(k.replaceAll("_", " ") + (v ? "" : " *"), v.length > 60 || v.includes("\n") ? h("textarea", { name: "f:" + k, rows: "5", class: "text-input" }, v) : input("f:" + k, { value: v, required: true }))));
    }
    const f = form([field(t("template"), template), field(t("about"), about), field(t("title"), title), h("p", { class: "caption-2 muted" }, t("fieldsHint")), area], t("create"), async (v) => {
      const values = Object.fromEntries(Object.entries(v).filter(([k]) => k.startsWith("f:")).map(([k, x]) => [k.slice(2), x]));
      await api(`${base}/documents`, { body: { ...body(), values } });
      app.go("documents");
    });
    template.addEventListener("change", () => act(null, show));
    about.addEventListener("change", () => act(null, show));
    showPanel(t("newDocument"), f);
    return show();
  }
  main.replaceChildren(heading(t("documents"), add, create), h("p", { class: "view-sub muted" }, t("neverSent")), h("div", { class: "scroll" }, docs.length ? table([t("title"), t("kind"), t("version"), t("author"), t("created"), ""], docs.map((d) =>
    tr(d.title, t("d." + d.kind), String(d.version), d.author, when(d.at), h("a", { class: "btn button-sm", href: `/api${base}/documents/${d.id}`, download: "" }, `${t("download")} ${d.format.toUpperCase()}`))), t("documents")) : empty(t("none"))));
}

// ---------- administrator ----------
export async function usersView(main, app) {
  const users = await api("/users");
  const add = btn(t("addOfficer"), () => showPanel(t("addOfficer"), form([field(t("username"), input("username", { required: true, pattern: "[A-Za-z0-9_.\\-]{3,40}" })), field(t("fullName"), input("full_name")),
    field(t("password"), input("password", { type: "password", required: true, minlength: "10", maxlength: "72", autocomplete: "new-password" }), t("passwordHint")), field(t("role"), select("role", [["IO", t("IO")], ["ADMIN", t("ADMIN")]]))],
  t("create"), async (v) => { await api("/users", { body: v }); app.go("users"); })), { kind: "btn-primary", icon: "plus" });
  const reset = (u) => showPanel(`${t("newPassword")}: ${u.username}`, form([field(t("newPassword"), input("password", { type: "password", required: true, minlength: "10", maxlength: "72", autocomplete: "new-password" }), t("passwordHint"))],
    t("save"), async (v) => { await api(`/users/${u.id}`, { method: "PATCH", body: v }); app.go("users"); }));
  main.replaceChildren(heading(t("officers"), add), h("div", { class: "scroll" }, table([t("username"), t("fullName"), t("role"), t("active"), ""], users.map((u) => tr(u.username, u.full_name, t(u.role), u.active ? "✓" : "–",
    h("span", { class: "chips" }, btn(t("newPassword"), () => reset(u), { kind: "btn-quiet" }), btn(t(u.active ? "turnOff" : "turnOn"), async () => { await api(`/users/${u.id}`, { method: "PATCH", body: { active: !u.active } }); app.go("users"); }, { kind: "btn-quiet" })))), t("officers"))));
}

export async function auditView(main) {
  const rows = h("tbody");
  const more = btn(t("more"), load);
  let before = "";
  async function load() {
    const found = await api("/audit" + before);
    rows.append(...found.map((r) => tr(when(r.at), r.username, r.computer, r.action, r.crime_no, h("span", { class: "clip", title: r.files }, r.files), h("span", { class: "clip", title: r.model }, r.model))));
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
  main.replaceChildren(heading(t("settings")), h("div", { class: "scroll" }, form(Object.entries(s).map(([k, v]) => field(t(k), input(k, { type: "number", value: String(v), required: true }))), t("save"),
    async (v) => { await api("/settings", { method: "PUT", body: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, +x])) }); toast("✓"); })));
}

export async function modelView(main, app) {
  const models = await api("/models");
  main.replaceChildren(heading(t("model"), h("a", { class: "btn button-sm", href: "/api/anonymous-export", download: "" }, t("anonymous"))), h("p", { class: "view-sub muted" }, t("anonymousHint")), h("div", { class: "scroll" },
    table([t("modelWord"), t("version"), t("licence"), "SHA-256", ""], models.map((m) => tr(m.name, m.version, m.licence, h("span", { class: "hash caption-5" }, m.sha256),
      m.in_use ? h("span", { class: "tag" }, t("inUse")) : m.installed ? btn(t("use"), async () => { await api("/models", { method: "PUT", body: { id: m.id } }); app.go("model"); }) : t("notInstalled"))), t("model")),
    h("h2", { class: "title-3" }, t("installModel")), h("p", { class: "muted" }, t("installHint")), folderForm(t("installModel"), async (v) => { await api("/models", { body: v }); app.go("model"); })));
}
