import "@fontsource-variable/geist";
import "@fontsource-variable/noto-sans-tamil";
import "./style.css";
import { act, api, btn, errorText, field, form, h, heading, hidePanel, hideToast, input, inWindow, languageButton, mark, still, toast, whenLanguage, whenSignedOut } from "./api.js";
import { graphView } from "./casegraph.js";
import { icon } from "./icons.js";
import { paperView } from "./paper.js";
import { lang, setLang, t } from "./strings.js";
import { startTour } from "./tour.js";
import { trailView } from "./trail.js";
import { askView, auditView, casesView, documentsView, filesView, matchesView, modelView, settingsView, shareCase, usersView } from "./views.js";

const main = document.getElementById("main"), side = document.getElementById("sidebar");
const VIEWS = { cases: casesView, files: filesView, paper: paperView, ask: askView, trail: trailView, graph: graphView, matches: matchesView, documents: documentsView, users: usersView, audit: auditView, settings: settingsView, model: modelView };
const IN_CASE = ["files", "ask", "trail", "graph", "matches", "documents"], ADMIN = ["users", "audit", "settings", "model"];
const LABEL = { users: "officers" };
let user = null, view = null, viewArgs = {}, leave = [], themed = [], turn = 0, lockMinutes = 30, demo = false;        // demo: the sign-ins to show, or false

const app = {
  case: null,
  speech: false,
  onLeave: (fn) => leave.push(fn),
  onTheme: (fn) => themed.push(fn),
  async go(name, args = {}) {
    leave.forEach((fn) => fn());
    leave = []; themed = [];
    hidePanel(); hideToast();
    view = name; viewArgs = args;
    const mine = ++turn;
    drawSide();
    const page = h("div", { class: "view" }, h("p", { class: "empty muted busy" }, t("loading")));
    main.replaceChildren(page);
    try { await VIEWS[name](page, app, args); }
    catch (e) { if (mine === turn && e.status !== 401) page.replaceChildren(heading(t(LABEL[name] ?? name)), h("p", { class: "empty warn" }, errorText(e))); }
  },
  async openCase(id) {
    app.case = await api(`/cases/${id}`);
    await app.go(app.case.folder ? "ask" : "files");
  },
};

function drawSide() {
  const held = [...side.querySelectorAll("button")].indexOf(document.activeElement);       // the menu is drawn again: keep the keyboard where it was
  const was = side.querySelector("[aria-current]")?.offsetTop;
  side.hidden = !user;
  if (!user) return;
  const nav = (v) => h("button", { type: "button", class: "nav-item", "data-view": v, "aria-current": v === (view === "paper" ? "files" : view) ? "page" : null, onclick: () => app.go(v) }, icon({ cases: "folder" }[v] ?? v), h("span", {}, t(LABEL[v] ?? v)));
  const tool = (name, text, onclick) => h("button", { type: "button", class: "nav-item", "data-view": name, onclick }, icon(name === "tour" ? "question" : name), h("span", {}, text));
  side.replaceChildren(h("a", { class: "btn skip", href: "#main" }, t("toMain")), h("p", { class: "brand title-3" }, icon("logo"), t("app")),
    h("nav", { class: "nav-items", "aria-label": t("mainMenu") }, user.role === "ADMIN" ? ADMIN.map(nav) : [nav("cases"), app.case && [h("p", { class: "section-label caption-3" }, app.case.crime_no), IN_CASE.map(nav), tool("share", t("shareCase"), () => shareCase(app))]].flat(2).filter(Boolean)),
    h("div", { class: "sidebar-foot" }, h("p", { class: "caption-1" }, user.full_name || user.username),
      tool("tour", t("tour"), () => startTour(app, user, !!demo)),
      tool("theme", t("theme"), switchTheme),
      tool("out", t("signOut"), (e) => act(e.currentTarget, async () => { await api("/logout", { method: "POST" }); await begin(); }))));
  if (held >= 0) (side.querySelectorAll("button")[held] ?? side.querySelector("[aria-current]"))?.focus({ preventScroll: true });
  // The marker slides from the last page to this one.
  const now = side.querySelector("[aria-current]");
  if (was == null || !now || was === now.offsetTop || still()) return;
  const move = { duration: 240, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" };
  now.animate([{ transform: `translateY(${was - now.offsetTop}px)` }, { transform: "none" }], { ...move, pseudoElement: "::before" });
  now.animate([{ color: "var(--nav-muted)" }, { color: "var(--nav)" }], move);
}

// The language and colours chosen last are used the next time the app opens on this computer.
const keepLook = () => api("/look", { body: { lang, theme: document.documentElement.dataset.theme }, background: true }).catch(() => {});

function switchTheme() {
  const swap = () => {
    document.documentElement.dataset.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    themed.forEach((fn) => fn());
    keepLook();
  };
  document.startViewTransition && !still() ? document.startViewTransition(swap) : swap();       // one soft fade, not a flash
}

const ABOUT = { aboutAsk: "ask", aboutTrail: "trail", aboutGraph: "graph", aboutSafe: "lock" };
const about = () => h("section", { class: "about" }, h("p", { class: "about-name" }, icon("logo"), t("app")), h("p", { class: "about-title" }, t("aboutTitle")),
  h("ul", { class: "about-list" }, Object.entries(ABOUT).map(([k, i]) => h("li", {}, icon(i), h("div", {}, h("p", { class: "title-4" }, t(k)), h("p", { class: "about-text" }, t(k + "Text")))))));

function gate(title, text, fields, button, submit, help = [], extra = []) {
  leave.forEach((fn) => fn());
  leave = [];
  turn++;
  hidePanel();
  user = null; app.case = null; app.caseFilter = null;
  document.querySelector(".tour")?.remove();        // locked while the tour was open
  drawSide();
  const f = form(fields, button, submit, extra);
  main.replaceChildren(h("div", { class: "gate" }, languageButton(), about(), h("div", { class: "gate-side" }, h("div", { class: "gate-box card" }, h("h1", { class: "heading-5" }, title), h("p", { class: "muted" }, text), f), help.length > 0 && h("ul", { class: "gate-help caption-2 muted" }, help.map((x) => h("li", {}, x))))));
  (f.querySelector("input") ?? f.querySelector("button")).focus();
}
const account = (fresh) => [field(t("username"), input("username", { required: true, autocomplete: "username" })), fresh && field(t("fullName"), input("full_name")),
  field(t("password"), input("password", { type: "password", required: true, minlength: fresh ? "10" : null, autocomplete: fresh ? "new-password" : "current-password" }), fresh && t("passwordHint"))].filter(Boolean);

// The right password: the logo's trail runs from the circle to the diamond, then the app opens.
async function welcome() {
  if (still()) return;
  main.querySelector(".gate-box").append(h("div", { class: "gate-in", role: "status" }, icon("logo"), h("p", { class: "title-3" }, t("signedIn"))));
  await new Promise((done) => setTimeout(done, 1000));
}

// Opens a second window on its own made-up data. Real cases stay behind the password.
const tryDemo = () => (inWindow ? [btn(t("demoOpen"), () => inWindow.invoke("open_demo"))] : []);

function signIn(text = t(demo ? "demoText" : "signInText")) {
  const enter = async (v, f) => {
    try { await api("/login", { body: v }); }
    catch (e) {
      const box = f.elements.password;
      mark(box, errorText(e));
      return box.select();
    }
    await welcome();
    await begin();
  };
  if (demo) {
    const fill = (d) => (e) => { const f = e.currentTarget.form; for (const k of ["username", "password"]) { f.elements[k].value = d[k]; f.elements[k].dispatchEvent(new Event("input")); } f.querySelector("[type=submit]").focus(); };
    const logins = h("div", { class: "demo-logins", role: "group", "aria-label": t("demoLogins") }, h("p", { class: "caption-2 muted" }, t("demoLogins")),
      demo.map((d) => h("button", { type: "button", class: "btn", onclick: fill(d) }, h("span", {}, t(d.role)), h("span", { class: "caption-2 muted" }, `${d.username} / ${d.password}`))));
    return gate(t("demoTitle"), text, [logins, ...account(false)], t("signIn"), enter);
  }
  gate(t("signIn"), text, account(false), t("signIn"), enter,
    [t("helpAccount"), t("helpTries"), t("helpLock", { n: lockMinutes }), t("helpLog")], tryDemo());
}
async function begin() {
  const s = await api("/state");
  lockMinutes = s.lock_minutes; demo = s.demo; app.speech = s.speech;
  if (s.setup) return gate(t("setupTitle"), t("setupText"), account(true), t("create"), async (v) => { await api("/setup", { body: v }); await api("/login", { body: v }); await begin(); }, [], tryDemo());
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
  if (!user.toured) await startTour(app, user, !!demo);
}

// The backend decides when to lock. This only clears the screen at the same moment.
let idle;
function watchIdle(minutes) {
  const restart = () => { clearTimeout(idle); if (user) idle = setTimeout(async () => { await api("/logout", { method: "POST" }).catch(() => {}); signIn(t("e.locked")); }, minutes * 60000); };
  onpointerdown = onkeydown = restart;
  restart();
}
whenLanguage(async () => {
  setLang(lang === "en" ? "ta" : "en");
  keepLook();
  await (user ? app.go(view, viewArgs) : begin());
  main.querySelector(".language")?.focus();
});
whenSignedOut((why) => { if (user) signIn(t(why === "locked" ? "e.locked" : "e.login")); });

async function open() {
  setLang(lang);
  const { look } = await api("/state");
  setLang(look.lang);
  document.documentElement.dataset.theme = look.theme;
  await begin();
}
open().catch((e) => toast(errorText(e)));
