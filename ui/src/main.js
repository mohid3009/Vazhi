import "@fontsource-variable/geist";
import "@fontsource-variable/noto-sans-tamil";
import "./style.css";
import { act, api, errorText, field, form, h, hidePanel, input, toast, whenSignedOut } from "./api.js";
import { graphView } from "./casegraph.js";
import { icon } from "./icons.js";
import { lang, setLang, t } from "./strings.js";
import { trailView } from "./trail.js";
import { askView, auditView, casesView, documentsView, filesView, matchesView, modelView, settingsView, usersView } from "./views.js";

const main = document.getElementById("main"), side = document.getElementById("sidebar");
const VIEWS = { cases: casesView, files: filesView, ask: askView, trail: trailView, graph: graphView, matches: matchesView, documents: documentsView, users: usersView, audit: auditView, settings: settingsView, model: modelView };
const IN_CASE = ["files", "ask", "trail", "graph", "matches", "documents"], ADMIN = ["users", "audit", "settings", "model"];
const LABEL = { users: "officers" };
let user = null, view = null, viewArgs = {}, leave = [], themed = [], turn = 0;

const app = {
  case: null,
  onLeave: (fn) => leave.push(fn),
  onTheme: (fn) => themed.push(fn),
  async go(name, args = {}) {
    leave.forEach((fn) => fn());
    leave = []; themed = [];
    hidePanel();
    view = name; viewArgs = args;
    const mine = ++turn;
    drawSide();
    const page = h("div", { class: "view" }, h("p", { class: "empty muted" }, t("loading")));
    main.replaceChildren(page);
    try { await VIEWS[name](page, app, args); }
    catch (e) { if (mine === turn && e.status !== 401) page.replaceChildren(h("p", { class: "empty warn" }, errorText(e))); }
  },
  async openCase(id) {
    app.case = await api(`/cases/${id}`);
    await app.go(app.case.folder ? "ask" : "files");
  },
};

function drawSide() {
  side.hidden = !user;
  if (!user) return;
  const other = lang === "en" ? "ta" : "en";
  // Main actions carry both languages, whichever one is chosen.
  const nav = (v) => h("button", { type: "button", class: "nav-item", "aria-current": v === view ? "page" : null, onclick: () => app.go(v) }, icon({ cases: "folder" }[v] ?? v),
    h("span", { class: "nav-text" }, h("span", {}, t(LABEL[v] ?? v)), h("span", { class: "caption-5" }, t(LABEL[v] ?? v, {}, other))));
  side.replaceChildren(h("p", { class: "brand title-3" }, t("app")),
    h("nav", { class: "nav-items" }, user.role === "ADMIN" ? ADMIN.map(nav) : [nav("cases"), app.case && [h("p", { class: "section-label caption-3" }, app.case.crime_no), IN_CASE.map(nav)]].flat(2).filter(Boolean)),
    h("div", { class: "sidebar-foot" }, h("p", { class: "caption-2 muted" }, user.full_name || user.username),
      h("div", { class: "foot-actions" }, h("button", { type: "button", class: "btn button-sm", lang: other, onclick: () => { setLang(other); app.go(view, viewArgs); } }, other === "ta" ? "தமிழ்" : "English"),
        h("button", { type: "button", class: "btn-icon", "aria-label": t("theme"), title: t("theme"), icon: "theme", onclick: switchTheme }),
        h("button", { type: "button", class: "btn-icon", "aria-label": t("signOut"), title: t("signOut"), icon: "out", onclick: (e) => act(e.currentTarget, async () => { await api("/logout", { method: "POST" }); await begin(); }) }))));
}

function switchTheme() {
  const dark = document.documentElement.dataset.theme === "dark" || (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
  localStorage.theme = document.documentElement.dataset.theme = dark ? "light" : "dark";
  themed.forEach((fn) => fn());
}

function gate(title, text, fields, button, submit) {
  leave.forEach((fn) => fn());
  leave = [];
  turn++;
  hidePanel();
  user = null; app.case = null;
  drawSide();
  const f = form(fields, button, submit, [h("button", { type: "button", class: "btn btn-quiet button-sm", onclick: () => { setLang(lang === "en" ? "ta" : "en"); begin(); } }, lang === "en" ? "தமிழ்" : "English")]);
  main.replaceChildren(h("div", { class: "gate" }, h("div", { class: "gate-box" }, h("p", { class: "title-3" }, t("app")), h("h1", { class: "heading-5" }, title), h("p", { class: "muted" }, text), f)));
  f.querySelector("input").focus();
}
const account = (fresh) => [field(t("username"), input("username", { required: true, autocomplete: "username" })), fresh && field(t("fullName"), input("full_name")),
  field(t("password"), input("password", { type: "password", required: true, minlength: fresh ? "10" : null, autocomplete: fresh ? "new-password" : "current-password" }), fresh && t("passwordHint"))].filter(Boolean);

function signIn(text = t("signInText")) {
  gate(t("signIn"), text, account(false), t("signIn"), async (v) => { await api("/login", { body: v }); await begin(); });
}
async function begin() {
  const s = await api("/state");
  if (s.setup) return gate(t("setupTitle"), t("setupText"), account(true), t("create"), async (v) => { await api("/setup", { body: v }); await api("/login", { body: v }); await begin(); });
  if (!s.user) return signIn();
  if (s.user.must_change) {
    return gate(t("ownPassword"), t("ownPasswordText"), [field(t("oldPassword"), input("old", { type: "password", required: true, autocomplete: "current-password" })),
      field(t("newPassword"), input("password", { type: "password", required: true, minlength: "10", maxlength: "72", autocomplete: "new-password" }), t("passwordHint"))],
    t("save"), async (v) => { await api("/password", { body: v }); await begin(); });
  }
  user = s.user;
  app.case = null;
  watchIdle(s.lock_minutes);
  await app.go(user.role === "ADMIN" ? "users" : "cases");
}

// The backend decides when to lock. This only clears the screen at the same moment.
let idle;
function watchIdle(minutes) {
  const restart = () => { clearTimeout(idle); if (user) idle = setTimeout(async () => { await api("/logout", { method: "POST" }).catch(() => {}); signIn(t("e.locked")); }, minutes * 60000); };
  onpointerdown = onkeydown = restart;
  restart();
}
whenSignedOut((why) => { if (user) signIn(t(why === "locked" ? "e.locked" : "e.login")); });

setLang(lang);
if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme;
begin().catch((e) => toast(errorText(e)));
