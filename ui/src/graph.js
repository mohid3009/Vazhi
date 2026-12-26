// Canvas graph on force-graph, adapted from the abyss project.
// Used for the case graph (free layout) and the money trail (fixed layout, arrows, amounts).
import ForceGraph from "force-graph";
import { forceX, forceY } from "d3-force-3d";
import { still } from "./api.js";
import { playOrder } from "./graphdata.js";

const withAlpha = (hex, a) => {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  return m ? `rgba(${parseInt(m[1], 16)}, ${parseInt(m[2], 16)}, ${parseInt(m[3], 16)}, ${a})` : hex;
};
const idOf = (x) => (typeof x === "object" ? x.id : x);

// The shape says what an item is, so nothing depends on colour.
function outline(ctx, kind, x, y, r) {
  const corners = { imei: [4, Math.PI / 4], account: [4, 0], case: [6, 0] }[kind];
  ctx.beginPath();
  if (kind === "phone" || kind === "unknown") return ctx.arc(x, y, r, 0, 2 * Math.PI);
  const [n, turn] = corners ?? [3, -Math.PI / 2];         // a triangle is where the money left the banks
  const k = r * 1.25;
  for (let i = 0; i < n; i++) ctx.lineTo(x + k * Math.cos(turn + (i * 2 * Math.PI) / n), y + k * Math.sin(turn + (i * 2 * Math.PI) / n));
  ctx.closePath();
}

export function createGraph(el, { onOpen, onLink, fixed = false, label = (n) => [n.label], linkLabel = () => "" }) {
  let colors = {}, font = "sans-serif", hover = null, focusId = null, adj = new Map(), fitted = false, playing, drawn = () => true;
  const radius = (n) => (fixed ? 11 : Math.sqrt(1 + Math.min(n.degree, 60) * 0.8) * 2.4 + 2);

  const refreshTheme = () => {
    const s = getComputedStyle(document.documentElement);
    const v = (n) => s.getPropertyValue(n).trim();
    colors = Object.fromEntries(["fg", "muted", "line", "accent", "card", "phone", "imei", "account", "case", "danger"].map((k) => [k, v("--" + k)]));
    colors.edge = withAlpha(colors.muted, 0.7);
    font = getComputedStyle(document.body).fontFamily || font;
  };
  refreshTheme();

  const measure = () => fg.width(el.clientWidth).height(el.clientHeight);
  const fit = () => {
    const key = el.parentElement?.querySelector(".key")?.offsetHeight ?? 0;       // it lies along the bottom, so the picture is centred above it
    measure(); fg.zoomToFit(0, (fixed ? 36 : 52) + key / 2);
    if (fg.zoom() > 1.6) fg.zoom(1.6);
    const c = fg.centerAt();
    fg.centerAt(c.x, c.y + key / 2 / fg.zoom());
  };
  // The same fit, but the camera glides there.
  const glide = () => {
    if (still()) return fit();
    const z = fg.zoom(), c = fg.centerAt();
    fit();
    const to = fg.zoom(), at = fg.centerAt();
    fg.zoom(z).centerAt(c.x, c.y);
    fg.zoom(to, 400).centerAt(at.x, at.y, 400);
  };
  // Shows the trail one payment at a time, with a dot travelling along each as it appears.
  function play(data) {
    clearInterval(playing);
    const order = playOrder(data), shown = new Set(), seen = new Set();
    const into = new Set(order.map((l) => idOf(l.target)));
    for (const n of data.nodes) if (!into.has(n.id)) seen.add(n.id);
    const show = () => fg.linkVisibility((l) => shown.has(l)).nodeVisibility(drawn = (n) => seen.has(n.id));
    show();
    playing = setInterval(() => {
      const l = order.shift();
      if (!l) { clearInterval(playing); return fg.linkVisibility(true).nodeVisibility(drawn = () => true); }
      shown.add(l); seen.add(idOf(l.source)); seen.add(idOf(l.target));
      show();
      fg.emitParticle(l);
    }, Math.min(260, 2000 / order.length));       // two seconds at most, however long the trail
  }
  const lit = (id) => !hover || id === hover.id || adj.get(hover.id)?.has(id);
  const touches = (l) => hover && (idOf(l.source) === hover.id || idOf(l.target) === hover.id);
  const dashed = (l) => l.possible || l.match === "unknown";

  const fg = new ForceGraph(el)
    .backgroundColor("rgba(0,0,0,0)")
    .nodeLabel(() => "").linkLabel(() => "")          // the built-in tooltips write HTML; labels are drawn instead
    .linkColor((l) => (l.match === "missing" ? colors.danger : touches(l) ? colors.accent : colors.edge))
    .linkWidth((l) => (touches(l) ? 2.6 : fixed ? 1.6 : Math.min(1 + Math.log2(l.count || 1) * 0.35, 4)))
    .linkLineDash((l) => (dashed(l) ? [5, 4] : null))
    .linkCurvature((l) => l.curve ?? 0)
    .linkHoverPrecision(8)
    .linkDirectionalArrowLength(fixed ? 9 : 0).linkDirectionalArrowRelPos(0.82)
    .linkDirectionalParticleWidth(7).linkDirectionalParticleSpeed(0.035).linkDirectionalParticleColor(() => colors.imei)
    .warmupTicks(fixed ? 0 : 80).cooldownTicks(fixed ? 1 : 120)
    .enableNodeDrag(!fixed)
    .onEngineStop(() => { if (!fitted) { fitted = true; fixed ? fit() : glide(); } })
    .onNodeHover((n) => { hover = n; el.style.cursor = n ? "pointer" : ""; })
    .onLinkHover((l) => { if (!hover) el.style.cursor = l ? "pointer" : ""; })
    .onNodeClick((n) => onOpen(n))
    .onLinkClick((l) => onLink?.(l))
    .nodeCanvasObject((n, ctx, scale) => {
      const r = radius(n);
      ctx.globalAlpha = lit(n.id) ? 1 : 0.2;
      outline(ctx, n.kind, n.x, n.y, r);
      if (n.held === false || n.kind === "unknown") {        // we know of it, but hold no record of its own
        ctx.fillStyle = colors.card; ctx.fill();
        ctx.setLineDash([3, 2]); ctx.strokeStyle = colors.fg; ctx.lineWidth = 1.2; ctx.stroke(); ctx.setLineDash([]);
      } else {
        ctx.fillStyle = colors[n.kind] ?? colors.muted; ctx.fill();
      }
      if (n.id === focusId) { ctx.strokeStyle = colors.fg; ctx.lineWidth = 2.5 / scale; ctx.stroke(); }
      ctx.globalAlpha = 1;
    })
    // Names go on last and the busiest item first, so no name runs across another. The rest show on zoom or hover.
    .onRenderFramePost((ctx, scale) => {
      const taken = [], first = (n) => (n.id === focusId || n === hover ? 1e6 : n.degree);
      const { nodes } = fg.graphData();
      for (const n of [...nodes].sort((a, b) => first(b) - first(a))) if (Number.isFinite(n.x) && drawn(n)) name(n, ctx, scale, taken);
      ctx.globalAlpha = 1;
    })
    .nodePointerAreaPaint((n, color, ctx) => { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(n.x, n.y, radius(n) + 3, 0, 2 * Math.PI); ctx.fill(); });

  function name(n, ctx, scale, taken) {
      const r = radius(n), leaf = n.held === false && n.degree < 2;        // a contact seen once around the edge: named on zoom or hover
      if (fixed || scale > (leaf ? 2 : 1) || n.id === focusId || (hover && lit(n.id)) || n.degree >= 6) {
        const size = fixed ? 12 : 12 / scale, lines = label(n).filter(Boolean).map((x) => (x.length > 32 ? x.slice(0, 30) + "…" : x));
        ctx.textAlign = "center"; ctx.textBaseline = "top";
        ctx.font = `600 ${size}px ${font}`;
        const half = Math.max(...lines.map((x) => ctx.measureText(x).width)) / 2, top = n.y + r * 1.25 + size * 0.3, box = [n.x - half, top, n.x + half, top + size * 1.25 * lines.length];
        if (!fixed && taken.some((b) => box[0] < b[2] && b[0] < box[2] && box[1] < b[3] && b[1] < box[3])) return;
        taken.push(box);
        ctx.globalAlpha = lit(n.id) ? 1 : 0.2;
        lines.forEach((text, i) => {
          ctx.font = `${i ? 400 : 600} ${size}px ${font}`;
          const y = top + size * i * 1.25;
          ctx.strokeStyle = colors.card; ctx.lineWidth = size / 3; ctx.lineJoin = "round"; ctx.strokeText(text, n.x, y);
          ctx.fillStyle = i ? colors.muted : colors.fg; ctx.fillText(text, n.x, y);
        });
      }
  }

  if (fixed) {
    fg.linkCanvasObjectMode(() => "after").linkCanvasObject((l, ctx) => {
      const { source: a, target: b } = l;
      if (typeof a !== "object" || typeof b !== "object") return;
      // The middle of the drawn curve: force-graph bends a line sideways by half its curvature.
      const mx = (a.x + b.x) / 2 + (l.curve * (b.y - a.y)) / 2, my = (a.y + b.y) / 2 - (l.curve * (b.x - a.x)) / 2;
      const lines = linkLabel(l);
      ctx.font = `600 11px ${font}`;
      const w = Math.max(...lines.map((x) => ctx.measureText(x).width)) + 6;
      ctx.globalAlpha = !hover || touches(l) ? 1 : 0.2;
      ctx.fillStyle = colors.card; ctx.fillRect(mx - w / 2, my - 13, w, 26);
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      lines.forEach((x, i) => { ctx.font = `${i ? 400 : 600} 11px ${font}`; ctx.fillStyle = i ? colors.muted : colors.fg; ctx.fillText(x, mx, my - 6 + i * 12); });
      ctx.globalAlpha = 1;
    });
  } else {
    fg.d3Force("x", forceX(0).strength(0.06)).d3Force("y", forceY(0).strength(0.06));
    fg.d3Force("charge").strength(-220);
    fg.d3Force("link").distance(70);
  }

  const ro = new ResizeObserver(() => {
    if (!el.clientWidth) return;                       // hidden behind the table view
    measure();
    if (fixed && fitted) fit();                        // the whole trail stays visible when the side panel opens
  });
  ro.observe(el);

  return {
    set(data, { focus = null, refit = true } = {}) {
      focusId = focus;
      adj = new Map();
      for (const l of data.links) {
        const s = idOf(l.source), d = idOf(l.target);
        (adj.get(s) ?? adj.set(s, new Set()).get(s)).add(d);
        (adj.get(d) ?? adj.set(d, new Set()).get(d)).add(s);
      }
      if (refit) fitted = false;
      measure();
      if (fixed && !still()) play(data);        // first: drawing replaces the ids in the links with the items themselves
      fg.graphData(data);
      if (refit) setTimeout(fit, 60);         // a first look at once, then a final fit when the layout settles
    },
    focus(id) { focusId = id; },
    refreshTheme,
    zoomToFit: fit,
    destroy() { clearInterval(playing); ro.disconnect(); fg._destructor?.(); },
  };
}
