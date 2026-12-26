// Case records -> what the graph shows. Based on abyss, but links use exact ids and are never guessed from titles.
export const CONTACTS_EACH = 50;

export const matchesQuery = (n, query) => {
  const q = query.trim().toLowerCase();
  return !q || n.value.toLowerCase().includes(q) || (n.name ?? "").toLowerCase().includes(q);
};

// start: ids whose links are shown, or null for the whole case.
// A start item shows every handset, account and case link, and its 50 most frequent contacts.
export function graphData(g, { start = null, minCalls = 1, services = false, kinds = null, path = null } = {}) {
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  if (path) {
    const ids = new Set(path.flatMap((l) => [l.source, l.target]));
    return finish(g, byId, ids, path);
  }
  const allowed = (n) => (services || !n.service) && (!kinds || kinds.has(n.kind));
  let links = g.links.filter((l) => allowed(byId.get(l.source)) && allowed(byId.get(l.target)));
  const ids = new Set();
  if (start) {
    const keep = new Set();
    for (const id of start) {
      if (!byId.has(id)) continue;
      ids.add(id);
      const mine = links.filter((l) => l.source === id || l.target === id);
      const calls = mine.filter((l) => l.kind === "called" && l.count >= minCalls).sort((a, b) => b.count - a.count).slice(0, CONTACTS_EACH);
      for (const l of [...mine.filter((l) => l.kind !== "called"), ...calls]) keep.add(l);
    }
    links = links.filter((l) => keep.has(l));
  } else {
    links = links.filter((l) => l.kind !== "called" || l.count >= minCalls);
  }
  for (const l of links) ids.add(l.source).add(l.target);
  return finish(g, byId, ids, links);
}

// Copies, because the drawing library writes positions into what it is given.
function finish(g, byId, ids, links) {
  const degree = new Map();
  for (const l of links) for (const id of [l.source, l.target]) degree.set(id, (degree.get(id) ?? 0) + 1);
  const nodes = [...ids].map((id) => ({ ...byId.get(id), degree: degree.get(id) ?? 0 }));
  return { nodes, links: links.map((l) => ({ ...l })), hidden: g.nodes.length - nodes.length };
}

/** Where to look first: handsets and items shared with other cases, then whoever has the most contacts. */
export function highlights(g, most = 6) {
  const byId = new Map(g.nodes.map((n) => [n.id, n])), found = new Map(), contacts = new Map(), users = new Map();
  for (const l of g.links) {
    const ends = [byId.get(l.source), byId.get(l.target)];
    if (ends.some((n) => n.service)) continue;
    if (l.kind === "called") for (const n of ends) contacts.set(n, (contacts.get(n) ?? 0) + 1);
    if (l.kind === "handset") { const m = ends.find((n) => n.kind === "imei"); users.set(m, (users.get(m) ?? 0) + 1); }
    if (l.kind === "case") { const n = ends.find((x) => x.kind !== "case"); found.set(n.id, { node: n, why: "inCase", n: ends.find((x) => x.kind === "case").label }); }
  }
  for (const [node, n] of users) if (n > 1) found.set(node.id, { node, why: "sharedBy", n });
  const busy = [...contacts].filter(([node, n]) => n > 1 && !found.has(node.id)).sort((a, b) => b[1] - a[1]).slice(0, Math.max(2, most - found.size)).map(([node, n]) => ({ node, why: "contactsN", n }));
  const urgent = [...found.values()].sort((a, b) => (b.why === "sharedBy") - (a.why === "sharedBy"));
  return [...urgent.slice(0, most - Math.min(2, busy.length)), ...busy].slice(0, most);
}

// Fixed places for the money trail: one column for each hop, earliest at the top.
/** The order the money moved, for playing the trail: left to right, then by time. */
export function playOrder({ nodes, links }) {
  const x = new Map(nodes.map((n) => [n.id, n.x ?? n.fx])), key = (l) => `${l.date ?? ""} ${l.time ?? ""}`;
  return [...links].sort((a, b) => x.get(a.source) - x.get(b.source) || key(a).localeCompare(key(b)));
}

export function trailLayout(trail) {
  const arrived = new Map();
  for (const e of trail.edges) {
    const at = `${e.date}T${e.time ?? "99"}`;
    if (!arrived.has(e.target) || at < arrived.get(e.target)) arrived.set(e.target, at);
  }
  const columns = new Map();
  for (const n of trail.nodes) (columns.get(n.column) ?? columns.set(n.column, []).get(n.column)).push(n);
  const nodes = [];
  for (const [c, ns] of columns) {
    ns.sort((a, b) => (arrived.get(a.id) ?? "").localeCompare(arrived.get(b.id) ?? ""));
    ns.forEach((n, i) => nodes.push({ ...n, degree: 2, fx: c * 170, fy: (i - (ns.length - 1) / 2) * 140 }));
  }
  const column = new Map(trail.nodes.map((n) => [n.id, n.column]));
  const seen = new Map();
  const links = trail.edges.map((e) => {
    const pair = `${e.source}|${e.target}`, nth = seen.get(pair) ?? 0;
    seen.set(pair, nth + 1);
    const back = column.get(e.target) <= column.get(e.source);
    return { ...e, curve: back ? 0.35 : nth * 0.38 };       // so two payments, or money coming back, never hide each other
  });
  return { nodes, links };
}
