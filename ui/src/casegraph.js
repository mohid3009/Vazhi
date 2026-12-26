// Case graph: how phones, handsets, accounts and other cases are linked, with the rows behind every link.
import { act, api, btn, details, empty, fileName, h, heading, hidePanel, input, recordCard, rupees, select, showPanel, table, tabs, tr, when } from "./api.js";
import { icon } from "./icons.js";
import { createGraph } from "./graph.js";
import { graphData, highlights, matchesQuery } from "./graphdata.js";
import { t } from "./strings.js";

const name = (n) => (n.name ? `${n.name}, ${n.label}` : n.label);
const ICON = { phone: "phone", imei: "handset", account: "bank", case: "folder" };
const badge = (kind) => h("span", { class: `badge is-${kind}` }, icon(ICON[kind]));

export async function graphView(main, app, { start = null } = {}) {
  const base = `/cases/${app.case.id}`;
  const g = await api(`${base}/graph`);
  if (!g.nodes.length) return main.replaceChildren(heading(t("graph")), h("div", { class: "scroll" }, empty(t("graphNone"), btn(t("goFiles"), () => app.go("files")))));
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  // A large case opens on its busiest item, because thousands of dots help nobody.
  const busiest = () => [...g.links].sort((a, b) => b.count - a.count)[0]?.source;
  const whole = graphData(g, { minCalls: 2 });
  const view = { start: start && byId.has(start) ? new Set([start]) : whole.nodes.length > 300 ? new Set([busiest()]) : null, minCalls: start ? 1 : 2, services: false, path: null, kinds: new Set(["phone", "imei", "account", "case"]) };
  let focus = start, connecting = null;

  const picture = h("div", { class: "canvas", role: "img", "aria-label": `${t("graph")}. ${t("tableView")}` });
  const list = h("div", { class: "scroll", hidden: true });
  const count = h("li");
  const graph = createGraph(picture, { onOpen: openNode, onLink: openLink, onClear: () => { if (!connecting) { focus = null; graph.focus(null); hidePanel(); } },
    label: (n) => (n.name ? [n.name, n.label] : [n.label]), linkLabel: (l, short) => (l.kind !== "called" ? !short && t("l." + l.kind) : short ? String(l.count) : t("callsN", { n: l.count })) });
  app.onLeave(() => graph.destroy());
  app.onTheme(() => graph.refreshTheme());

  function draw(refit = true) {
    const d = graphData(g, view);
    list.replaceChildren(table([t("from"), t("links"), t("to"), t("count"), t("first"), t("last"), ""], d.links.map((l) =>
      tr(name(byId.get(l.source)), t("l." + l.kind), name(byId.get(l.target)), String(l.count), when(l.first), when(l.last), btn(t("record"), () => openLink(l), { kind: "btn-quiet" }))), t("graph")));
    count.textContent = t("showing", { n: d.nodes.length, h: d.hidden });
    graph.set(d, { focus, refit });
  }

  async function openLink(l) {
    const id = (x) => (typeof x === "object" ? x.id : x);
    const a = byId.get(id(l.source)), b = byId.get(id(l.target));
    const box = h("div", { class: "records" });
    let offset = 0;
    const load = async () => {
      const rows = await api(`${base}/proof?link=${encodeURIComponent(l.id)}&offset=${offset}`);
      offset += rows.length;
      box.append(...rows.map(recordCard));
      more.hidden = rows.length < 100;
    };
    const more = btn(t("more"), load, { hidden: true });
    showPanel(t("l." + l.kind), h("p", { class: "body-5" }, `${name(a)} – ${name(b)}`),
      h("p", { class: "muted" }, `${t("count")}: ${l.count}` + (l.first ? `. ${when(l.first)} – ${when(l.last)}` : "")), box, more);
    await act(null, load);
  }

  async function openNode(n) {
    if (connecting && n.id !== connecting) return connect(connecting, n.id);
    focus = n.id;
    graph.focus(n.id);
    const shared = n.kind === "case" ? g.links.filter((l) => l.source === n.id || l.target === n.id) : [];
    if (shared.length === 1) return openLink(shared[0]);
    if (n.kind === "case") return showPanel(`${t("k.case")} ${n.label}`, ...shared.map((l) => btn(name(byId.get(l.source === n.id ? l.target : l.source)), () => openLink(l), { kind: "btn-quiet row-btn" })));
    const top = [h("p", { class: "kind-line" }, badge(n.kind), h("span", {}, t("k." + n.kind) + (n.name ? `, ${n.label}` : ""))), !n.held && h("p", { class: "warn" }, t("notHeld"))];
    const actions = h("div", { class: "panel-actions" },
      btn(t("expand"), () => { view.path = null; view.start = new Set([...(view.start ?? []), n.id]); draw(); }),
      btn(t("startHere"), () => { view.path = null; view.start = new Set([n.id]); view.minCalls = 1; slider.value = 1; label(); draw(); }),
      btn(t("connectTo"), () => { connecting = n.id; showPanel(name(n), h("p", {}, t("pickSecond")), finder((x) => connect(n.id, x.id)), btn(t("cancel"), () => { connecting = null; openNode(n); }, { kind: "btn-quiet" })); }),
      n.kind === "account" && n.held && btn(t("openTrail"), async () => {
        const found = (await api(`${base}/transactions?q=${encodeURIComponent(n.value)}`)).filter((x) => x.account === n.value);
        app.go("trail", { transaction: (found.find((x) => x.credit) ?? found[0]).id });
      }));
    const box = h("div", { class: "preview" }, h("p", { class: "muted" }, t("loading")));
    showPanel(n.name ?? n.label, ...top, box, actions);
    const [p] = await Promise.all([act(null, () => api(`${base}/profile?kind=${n.kind}&value=${encodeURIComponent(n.value)}`)), act(null, () => preview(base, n, box))]);
    if (p && box.isConnected) actions.after(...profileParts(p));
  }

  async function connect(a, b) {
    connecting = null;
    const steps = await act(null, () => api(`${base}/path?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`));
    if (steps === undefined) return;
    if (!steps) return showPanel(t("pathTitle"), h("p", {}, t("noPath")));
    view.path = steps;
    focus = a;
    draw();
    showPanel(t("pathTitle"), h("ol", { class: "steps" }, steps.map((l) => h("li", {}, btn(`${name(byId.get(l.source))} – ${name(byId.get(l.target))}`, () => openLink(l), { kind: "btn-quiet row-btn" }), h("span", { class: "caption-2 muted" }, `${t("l." + l.kind)}, ${l.count}`)))),
      btn(t("wholeCase"), () => { view.path = view.start = null; draw(); }));
  }

  function finder(onpick) {
    const out = h("div", { class: "pick-list" });
    const box = input("find", { type: "search", placeholder: t("search"), "aria-label": t("search"), oninput: () => {
      const found = box.value.trim() ? g.nodes.filter((n) => matchesQuery(n, box.value)).slice(0, 12) : [];
      out.replaceChildren(...found.map((n) => btn(`${name(n)} (${t("k." + n.kind)})`, () => { out.replaceChildren(); box.value = ""; return onpick(n); }, { kind: "btn-quiet row-btn" })));
    } });
    return h("div", { class: "finder" }, box, out);
  }

  const slider = h("input", { type: "range", min: "1", max: "20", value: String(view.minCalls), oninput: () => { view.minCalls = +slider.value; view.path = null; label(); draw(false); } });
  const sliderText = h("span");
  const label = () => { sliderText.textContent = t("minCalls", { n: slider.value }); };
  label();
  const bar = h("div", { class: "graph-bar card" }, finder((n) => { view.path = null; view.start = new Set([n.id]); draw(); return openNode(n); }),
    btn(t("wholeCase"), () => { view.start = view.path = null; draw(); }),
    details(t("options"), h("label", { class: "slider caption-2" }, sliderText, slider),
      h("label", { class: "check caption-2" }, h("input", { type: "checkbox", onchange: (e) => { view.services = e.target.checked; draw(); } }), t("services"))));
  const kinds = ["phone", "imei", "account", "case"].filter((k) => g.nodes.some((n) => n.kind === k));
  const key = h("ul", { class: "key card caption-2" }, kinds.map((k) => h("li", {}, h("button", { type: "button", class: "key-kind", "aria-pressed": "true", title: t("hideKind"), onclick: (e) => {
    view.kinds.has(k) ? view.kinds.delete(k) : view.kinds.add(k);
    e.currentTarget.setAttribute("aria-pressed", String(view.kinds.has(k)));
    draw();
  } }, badge(k), t("k." + k)))), h("li", {}, h("i", { class: "ghost-mark" }), t("keyGhost")), h("li", {}, h("i", { class: "thick-mark" }), t("keyThick")), count);
  const side = h("aside", { class: "side" }, h("h2", { class: "title-3" }, t("lookFirst")), h("p", { class: "caption-2 muted" }, t("lookHint")), h("ul", { class: "act-list" }, highlights(g).map(({ node: n, why, n: amount }) =>
    h("li", {}, h("button", { type: "button", class: "act-item with-badge", onclick: () => showItem(n) }, badge(n.kind), h("span", {}, h("strong", {}, n.name ?? n.label), h("span", { class: "caption-2 muted" }, t(why, { n: amount }))))))));
  // An item that a filter hides is brought back before it is opened.
  function showItem(n) {
    if (!graphData(g, view).nodes.some((x) => x.id === n.id)) { view.path = null; view.start = new Set([n.id]); view.minCalls = 1; slider.value = 1; label(); draw(); }
    return openNode(n);
  }

  main.replaceChildren(heading(t("graph"), tabs([t("graphView"), t("tableView")], (i) => { picture.hidden = key.hidden = side.hidden = i === 1; list.hidden = i === 0; })), bar,
    h("div", { class: "split" }, h("div", { class: "stage" }, picture, list, key), side));
  draw();
  if (start && byId.has(start)) openNode(byId.get(start));
}

/** The document an item is in, opened at the row that mentions it. */
async function preview(base, n, box, file, at = 0) {
  const q = new URLSearchParams({ kind: n.kind, value: n.value, at });
  if (file) q.set("file", file);
  const p = await api(`${base}/preview?${q}`);
  if (!box.isConnected) return;
  const go = (f, i) => act(null, () => preview(base, n, box, f, i));
  const pick = p.files.length > 1 ? select("file", p.files.map((f) => [f.file, `${fileName(f.file)} (${f.n})`]), { "aria-label": t("document"), onchange: (e) => go(e.target.value, 0) }) : h("p", { class: "body-5" }, fileName(p.file));
  if (pick.options) pick.value = p.file;
  const wide = Math.max(1, ...p.rows.map((r) => r.cells.length));
  const line = (r) => h("tr", { class: [r.hit && "hit", r.row_no === p.heading && "head"].filter(Boolean).join(" ") || null }, h("th", { scope: "row" }, String(r.row_no ?? "")),
    r.cells.map((c, i) => h("td", { colspan: i === r.cells.length - 1 && r.cells.length < wide ? String(wide - i) : null }, c)));
  const image = () => { const src = new URLSearchParams({ file: p.file, page: p.page, value: n.value }); return h("img", { class: "page", src: `/api${base}/page-image?${src}`, alt: `${fileName(p.file)}, ${t("page", { n: p.page })}` }); };
  const sheet = () => h("div", { class: "sheet", tabindex: "0", role: "region", "aria-label": fileName(p.file) }, h("table", { class: "caption-2" }, h("tbody", {}, p.rows.map(line))));
  box.replaceChildren(h("h3", { class: "title-4" }, t("document")), pick,
    p.changed ? h("p", { class: "warn" }, t("previewChanged")) : p.pdf && p.page ? image() : sheet(),
    h("div", { class: "preview-foot caption-2 muted" }, h("span", {}, t("mentions", { n: p.total })), at > 0 && btn(t("firstMention"), () => go(p.file, 0), { kind: "btn-quiet" }), p.next != null && btn(t("nextMention"), () => go(p.file, p.next), { kind: "btn-quiet" })));
  box.querySelector(".hit")?.scrollIntoView({ block: "nearest" });
}

function profileParts(p) {
  const pair = (k, v) => v != null && v !== "" && [h("dt", {}, k), h("dd", {}, String(v))];
  const part = (title, ...content) => h("section", { class: "part" }, h("h3", { class: "title-4" }, title), content.flat());
  const out = [];
  for (const s of p.subscribers) {
    out.push(part(t("subscriber"), h("dl", {}, pair(t("name"), s.name), pair(t("relative"), s.relative), pair(t("dob"), s.dob), pair(t("address"), s.address), pair(t("idProof"), [s.id_type, s.id_number].filter(Boolean).join(" ")),
      pair(t("iccid"), s.iccid), pair(t("k.imei"), s.imei), pair(t("activated"), s.activated), pair(t("operator"), [s.operator, s.circle].filter(Boolean).join(", ")))));
  }
  if (p.calls?.n) out.push(part(t("calls"), h("dl", {}, pair(t("calls"), p.calls.n), pair(t("contacts"), p.calls.contacts), pair(t("first"), when(p.calls.first)), pair(t("last"), when(p.calls.last)))));
  if (p.days.length) {
    const most = Math.max(...p.days.map((d) => d.n));
    out.push(part(t("days"), h("ol", { class: "days" }, p.days.slice(-31).map((d) => h("li", {}, h("span", { class: "caption-2" }, when(d.day)), h("span", { class: "bar", style: `--w:${(d.n / most) * 100}%` }), h("span", { class: "caption-1" }, String(d.n)),
      h("span", { class: "caption-2 muted" }, `${d.first.slice(11, 16)}–${d.last.slice(11, 16)}`))))));
  }
  if (p.handsets.length) out.push(part(t("handsets"), p.handsets.map((x) => h("p", {}, `${x.imei} (${x.n})`))));
  if (p.phones.length) out.push(part(t("k.phone"), p.phones.map((x) => h("p", {}, `${x.phone} (${x.n})`))));
  if (p.accounts.length) out.push(part(t("accounts"), p.accounts.map((a) => h("p", {}, [a.number, a.holder, a.bank].filter(Boolean).join(", ")))));
  if (p.money?.n) out.push(part(t("trail"), h("dl", {}, pair(t("moneyIn"), rupees(p.money.credit ?? 0)), pair(t("moneyOut"), rupees(p.money.debit ?? 0)))));
  if (p.sessions.length) out.push(part(t("sessions"), p.sessions.slice(0, 10).map((s) => h("p", { class: "caption-2" }, `${when(s.started)}  ${s.public_ip ?? s.src_ip ?? ""}${s.public_port ? ":" + s.public_port : ""} → ${s.dst_ip ?? ""}`))));
  if (p.cases.length) out.push(part(t("otherCases"), p.cases.flatMap((c) => [h("p", { class: "body-5" }, c.crime_no), ...c.rows.map(recordCard)])));
  return out;
}
