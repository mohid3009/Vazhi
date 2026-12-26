// Money trail: follow one payment, see how sure each step is, and which accounts to act on first.
import { act, api, btn, details, empty, h, heading, hidePanel, input, recordCard, rupees, showPanel, sourceChips, table, tabs, tr, when } from "./api.js";
import { createGraph } from "./graph.js";
import { trailLayout } from "./graphdata.js";
import { icon } from "./icons.js";
import { preview } from "./preview.js";
import { t } from "./strings.js";

const short = (n) => (/^\d{9,}$/.test(n) ? "··" + n.slice(-4) : n);
const nodeName = (n) => n.number ?? t("k." + n.kind);
const ICON = { start: "user", held: "bank", need: "bank", left: "cash", unknown: "question" };
const badge = (role) => h("span", { class: `badge is-${role}` }, icon(ICON[role]));

export async function trailView(main, app, { transaction, record } = {}) {
  const base = `/cases/${app.case.id}`;
  const from = record ? { file: record.file, row_no: record.row, page: record.page } : { transaction };
  const data = await api(`${base}/trail?${new URLSearchParams(Object.entries(from).filter(([, v]) => v != null))}`);
  if (!data) return main.replaceChildren(heading(t("trail")), h("div", { class: "scroll" }, empty(t("trailNone"), btn(t("goFiles"), () => app.go("files")))));

  const role = (n) => (n.kind === "unknown" ? "unknown" : n.kind !== "account" ? "left" : n.number === data.start.account ? "start" : n.held ? "held" : "need");
  const ranks = new Map(data.act_first.map((a, i) => [a.node, i + 1]));
  data.nodes = data.nodes.map((n) => ({ ...n, role: role(n), rank: ranks.get(n.id) }));
  const names = new Map(data.nodes.map((n) => [n.id, n]));
  const picture = h("div", { class: "canvas", role: "img", "aria-label": `${t("trail")}. ${t("tableView")}` });
  const rows = data.edges.map((e) => {
    const r = tr(nodeName(names.get(e.source)), nodeName(names.get(e.target)), rupees(e.amount), when(e.date, e.time), [t("m." + e.match), e.possible && e.match !== "possible" && h("span", { class: "tag" }, t("verify"))], btn(t("record"), () => openEdge(e), { kind: "btn-quiet" }));
    return r;
  });
  const list = h("div", { class: "scroll", hidden: true }, table([t("from"), t("to"), t("amount"), t("when"), t("match"), ""], rows, t("trail")));

  // The rows of each file behind these payments, for the preview.
  const filesOf = (proofs) => {
    const files = new Map();
    for (const p of proofs) if (p.row_no != null) files.set(p.file, new Set([...(files.get(p.file) ?? []), `${p.page ?? ""}:${p.row_no}`]));
    return new Map([...files].map(([f, rows]) => [f, [...rows].join(",")]));
  };
  const showDocument = (proofs) => {
    const box = h("div", { class: "preview" }, h("p", { class: "muted" }, t("loading"))), files = filesOf(proofs);
    if (files.size) act(null, () => preview(base, box, { files }));
    return files.size > 0 && box;
  };
  function openEdge(e) {
    const notes = [e.possible && e.match !== "possible" && t("viaPossible"), e.mixed && t("mixed"), e.round && t("roundAmount"), ...e.warnings.map((w) => t(w))].filter(Boolean);
    showPanel(rupees(e.amount), h("p", { class: "body-5" }, t("m." + e.match)),
      h("p", { class: "muted" }, `${nodeName(names.get(e.source))} → ${nodeName(names.get(e.target))}, ${when(e.date, e.time)}`),
      notes.length > 0 && h("ul", { class: "notes" }, notes.map((n) => h("li", {}, n))), showDocument(e.proof), details(t("record"), e.proof.map(recordCard)));
  }
  function openNode(n) {
    const into = data.edges.filter((e) => e.target === n.id), out = data.edges.filter((e) => e.source === n.id);
    const line = (e, other) => btn(`${rupees(e.amount)}  ${nodeName(names.get(other))}`, () => openEdge(e), { kind: "btn-quiet row-btn" });
    graph.focus(n.id);
    // Its own statement first. Without one, the sender's row that names it.
    const mine = [...into.map((e) => e.proof[1] ?? e.proof[0]), ...out.map((e) => e.proof[0]), ...(data.act_first.find((a) => a.node === n.id)?.proof ?? [])];
    showPanel(n.holder ?? nodeName(n), h("p", { class: "kind-line" }, badge(n.role), h("span", {}, t("role." + n.role) + (n.holder ? `, ${n.number}` : ""))), n.bank && h("p", { class: "muted" }, n.bank),
      n.kind === "account" && !n.held && h("p", { class: "warn" }, t("noStatement")), n.rapid && h("p", { class: "warn" }, t("rapid")), showDocument(mine),
      into.length > 0 && h("section", {}, h("h3", { class: "caption-1 muted" }, t("moneyIn")), into.map((e) => line(e, e.source))),
      out.length > 0 && h("section", {}, h("h3", { class: "caption-1 muted" }, t("moneyOut")), out.map((e) => line(e, e.target))),
      n.kind === "account" && /^\d+$/.test(n.number) && btn(t("openGraph"), () => app.go("graph", { start: n.id })));
  }

  const graph = createGraph(picture, {
    fixed: true, onOpen: openNode, onLink: (l) => openEdge(data.edges.find((e) => e.id === l.id)),
    onClear: () => { graph.focus(null); hidePanel(); }, columnLabel: (i) => (i ? t("step", { n: i }) : t("start")),
    label: (n) => (n.holder ? [n.holder, short(n.number)] : [n.number ? short(n.number) : t("k." + n.kind)]),
    linkLabel: (l) => [rupees(l.amount), l.time ? l.time.slice(0, 5) : when(l.date)],
  });
  app.onLeave(() => graph.destroy());
  app.onTheme(() => graph.refreshTheme());

  const possible = (a) => a.possible && h("span", { class: "tag" }, t("verify"));
  const first = h("aside", { class: "side" },
    h("h2", { class: "title-3" }, t("actFirst")), h("p", { class: "caption-2 muted" }, t("actFirstHint")),
    h("ol", { class: "act-list" },
      data.act_first.map((a, i) => h("li", {}, h("button", { type: "button", class: "act-item ranked", onclick: () => openNode(names.get(a.node)) },
        h("span", { class: "rank" }, String(i + 1)), h("span", { class: "title-2" }, rupees(a.balance)), h("span", { class: "caption-2 muted" }, t("asOf", { when: when(a.date, a.time) })), h("span", { class: "body-5" }, a.number), a.holder && h("span", { class: "muted" }, a.holder), possible(a)),
      sourceChips(a.proof))),
      data.no_statement.map((a) => h("li", {}, h("button", { type: "button", class: "act-item ghost", onclick: () => openNode(names.get(a.node)) },
        h("span", { class: "body-5" }, a.number), h("span", {}, t("noStatement")), h("span", { class: "caption-2 muted" }, t("received", { amount: rupees(a.received) })), possible(a))))));

  const total = (es) => rupees(es.reduce((sum, e) => sum + +e.amount, 0));
  const cash = data.edges.filter((e) => ["ATM", "CASH"].includes(names.get(e.target).kind)), sure = cash.filter((e) => !e.possible), maybe = cash.filter((e) => e.possible);
  const stat = (kind, text) => h("li", {}, badge(kind), text);
  const accounts = data.nodes.filter((n) => n.kind === "account" && n.role !== "start").length;
  const stats = h("ul", { class: "stats caption-1" }, stat("start", t("startsAt", { amount: rupees(data.start.amount), account: data.start.account, when: when(data.start.date, data.start.time) })),
    stat("held", t("reached", { n: accounts })), cash.length > 0 && stat("left", t("cashOut", { amount: total(sure) }) + (maybe.length ? ` ${t("cashMaybe", { amount: total(maybe) })}` : "")),
    data.no_statement.length > 0 && stat("need", t("needStatement", { n: data.no_statement.length })));
  const pick = btn(t("trailPick"), () => pickPayment(app, base), { icon: "trail" });
  main.replaceChildren(
    heading(t("trail"), tabs([t("graphView"), t("tableView")], (i) => { picture.hidden = i === 1; list.hidden = i === 0; key.hidden = i === 1; }), pick),
    h("div", { class: "view-sub" }, stats, data.limits.length > 0 && h("p", { class: "warn" }, t("limits"))),
    h("div", { class: "split" }, h("div", { class: "stage" }, picture, list), first));
  const roles = ["start", "held", "need", "left", "unknown"].filter((r) => data.nodes.some((n) => n.role === r));
  const key = h("ul", { class: "key card caption-2" }, roles.map((r) => h("li", {}, badge(r), t("role." + r))),
    [["sure", "keySolid"], ["maybe", "keyDash"], ["gone", "keyRed"]].map(([k, text]) => h("li", {}, h("i", { class: `line-mark is-${k}` }), t(text))), h("li", {}, t("keyWide")));
  picture.parentElement.append(key);
  graph.set(trailLayout(data));
}

function pickPayment(app, base) {
  const results = h("div", { class: "pick-list" });
  const box = input("q", { type: "search", placeholder: t("trailSearch"), "aria-label": t("trailSearch") });
  let latest = 0;
  const load = async () => {
    const mine = ++latest;
    const found = await api(`${base}/transactions?q=${encodeURIComponent(box.value)}`);
    if (mine !== latest) return;            // a newer search has started
    results.replaceChildren(...found.map((x) => h("div", { class: "pick card" },
      h("p", { class: "body-4" }, rupees(x.debit ?? x.credit), h("span", { class: "muted" }, ` ${x.debit ? t("moneyOut") : t("moneyIn")}`)),
      h("p", { class: "caption-2 muted" }, `${x.account}, ${when(x.date, x.time)}`), h("p", { class: "caption-2" }, x.narration),
      btn(t("follow"), () => app.go("trail", { transaction: x.id }), { kind: "btn-primary" }))));
    if (!found.length) results.append(h("p", { class: "muted" }, t("none")));
  };
  let typing;
  box.addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(() => act(null, load), 250); });       // each search is written to the audit log
  showPanel(t("trailPick"), box, results);
  box.focus();
  return load();
}
