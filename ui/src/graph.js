// Canvas graph on force-graph, adapted from the abyss project.
// Used for the case graph (free layout) and the money trail (fixed layout, arrows, amounts).
import ForceGraph from "force-graph";
import { forceCollide, forceX, forceY } from "d3-force-3d";
import phone from "@phosphor-icons/core/assets/fill/phone-fill.svg?raw";
import imei from "@phosphor-icons/core/assets/fill/device-mobile-fill.svg?raw";
import account from "@phosphor-icons/core/assets/fill/bank-fill.svg?raw";
import other from "@phosphor-icons/core/assets/fill/folder-fill.svg?raw";
import user from "@phosphor-icons/core/assets/fill/user-fill.svg?raw";
import cash from "@phosphor-icons/core/assets/fill/money-wavy-fill.svg?raw";
import unknown from "@phosphor-icons/core/assets/fill/question-fill.svg?raw";
import { still } from "./api.js";
import { playOrder } from "./graphdata.js";

const withAlpha = (hex, a) => {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  return m ? `rgba(${parseInt(m[1], 16)}, ${parseInt(m[2], 16)}, ${parseInt(m[3], 16)}, ${a})` : hex;
};
const path = (svg) => new Path2D([...svg.matchAll(/ d="([^"]+)"/g)].map((m) => m[1]).join(" "));
const GLYPH = { phone: path(phone), imei: path(imei), account: path(account), case: path(other), start: path(user), need: path(account), left: path(cash), unknown: path(unknown) };       // drawn in a 256 square
const LINE = { called: "phone", handset: "imei", registered: "account", case: "case" };       // a line takes the colour of what it leads to
const ROLE = { start: "phone", held: "account", need: "imei", left: "case", unknown: "muted" };       // what an item is to the money trail
const idOf = (x) => (typeof x === "object" ? x.id : x);

// The shape says what an item is, so nothing depends on colour.
function outline(ctx, kind, x, y, r) {
  const corners = { imei: [4, Math.PI / 4], left: [4, Math.PI / 4], account: [4, 0], case: [6, 0] }[kind];
  ctx.beginPath();
  if (kind === "phone" || kind === "unknown") return ctx.arc(x, y, r, 0, 2 * Math.PI);
  const [n, turn] = corners ?? [3, -Math.PI / 2];         // a triangle is where the money left the banks
  const k = r * 1.25;
  for (let i = 0; i < n; i++) ctx.lineTo(x + k * Math.cos(turn + (i * 2 * Math.PI) / n), y + k * Math.sin(turn + (i * 2 * Math.PI) / n));
  ctx.closePath();
}

export function createGraph(el, { onOpen, onLink, onClear, fixed = false, label = (n) => [n.label], linkLabel = () => "", columnLabel = null }) {
  let colors = {}, font = "sans-serif", hover = null, focusId = null, adj = new Map(), fitted = false, playing, drawn = () => true;
  const radius = (n) => (fixed ? 18 : 11 + Math.sqrt(Math.min(n.degree, 60)) * 1.7);

  const refreshTheme = () => {
    const s = getComputedStyle(document.documentElement);
    const v = (n) => s.getPropertyValue(n).trim();
    colors = Object.fromEntries(["fg", "muted", "line", "accent", "card", "raised", "phone", "imei", "account", "case", "danger"].map((k) => [k, v("--" + k)]));
    colors.edge = withAlpha(colors.muted, 0.7);
    colors.line = Object.fromEntries(Object.entries(LINE).map(([k, c]) => [k, [withAlpha(colors[c], 0.5), colors[c], withAlpha(colors[c], 0.1)]]));      // at rest, chosen, dimmed
    font = getComputedStyle(document.body).fontFamily || font;
  };
  refreshTheme();

  const measure = () => fg.width(el.clientWidth).height(el.clientHeight);
  const fit = () => {
    const key = el.parentElement?.querySelector(".key")?.offsetHeight ?? 0;       // it lies along the bottom, so the picture is centred above it
    measure();
    const box = fg.getGraphBbox();
    if (!box) return;
    const [x0, x1] = box.x, [y0, y1] = box.y, side = fixed ? 84 : 56, up = fixed ? 74 : 40, down = fixed ? 56 : 48;       // room for the bands and the names
    const zoom = Math.min(1.6, (el.clientWidth - 16) / (x1 - x0 + 2 * side), (el.clientHeight - key - 24) / (y1 - y0 + up + down));
    fg.zoom(Math.max(zoom, 0.05)).centerAt((x0 + x1) / 2, (y0 - up + y1 + down) / 2 + key / 2 / zoom);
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
  // The item under the mouse, or else the one that was clicked, stands out with its neighbours. Everything else fades.
  const chosen = () => hover?.id ?? (adj.has(focusId) ? focusId : null);
  const lit = (id, c = chosen()) => !c || id === c || adj.get(c)?.has(id);
  const touches = (l, c = chosen()) => c && (idOf(l.source) === c || idOf(l.target) === c);
  const dashed = (l) => l.possible || l.match === "unknown" || l.kind === "case";
  const colorOf = (n) => colors[ROLE[n.role] ?? n.kind] ?? colors.muted;
  const moneyColor = (l) => (l.match === "missing" ? colors.danger : dashed(l) ? colors.imei : colors.phone);
  const most = () => Math.max(1, ...fg.graphData().links.map((l) => +l.amount || 0));
  const lineColor = (l) => { if (fixed) return withAlpha(moneyColor(l), touches(l) ? 1 : chosen() ? 0.12 : 0.75); const c = colors.line[l.kind]; return c ? c[touches(l) ? 1 : chosen() ? 2 : 0] : touches(l) ? colors.accent : colors.edge; };

  const fg = new ForceGraph(el)
    .backgroundColor("rgba(0,0,0,0)")
    .nodeLabel(() => "").linkLabel(() => "")          // the built-in tooltips write HTML; labels are drawn instead
    .linkColor((l) => lineColor(l))
    .linkWidth((l) => (fixed ? 1.6 + 5 * Math.sqrt((+l.amount || 0) / most()) + (touches(l) ? 1 : 0) : Math.min(1.4 + Math.log2(l.count || 1) * 0.7, 6) + (touches(l) ? 1 : 0)))
    .linkLineDash((l) => (dashed(l) ? [5, 4] : null))
    .linkCurvature((l) => l.curve ?? 0)
    .linkHoverPrecision(8)
    .linkDirectionalArrowLength(fixed ? 13 : 0).linkDirectionalArrowRelPos(0.86)
    .linkDirectionalParticleWidth(7).linkDirectionalParticleSpeed(0.035).linkDirectionalParticleColor(() => colors.imei)
    .warmupTicks(fixed ? 0 : 80).cooldownTicks(fixed ? 1 : 120)
    .enableNodeDrag(!fixed)
    .onEngineStop(() => { if (!fitted) { fitted = true; fixed ? fit() : glide(); } })
    .onNodeHover((n) => { hover = n; el.style.cursor = n ? "pointer" : ""; })
    .onLinkHover((l) => { if (!hover) el.style.cursor = l ? "pointer" : ""; })
    .onNodeClick((n) => onOpen(n))
    .onLinkClick((l) => onLink?.(l))
    .onBackgroundClick(() => onClear?.())
    .nodeCanvasObject((n, ctx, scale) => {
      const r = radius(n);
      ctx.globalAlpha = lit(n.id) ? 1 : 0.2;
      outline(ctx, n.role === "left" ? "left" : n.kind, n.x, n.y, r);
      if ((n.held === false && n.role !== "left") || n.kind === "unknown") {        // we know of it, but hold no record of its own
        ctx.fillStyle = colors.card; ctx.fill();
        ctx.setLineDash([3, 2]); ctx.strokeStyle = colorOf(n); ctx.lineWidth = 1.8; ctx.stroke(); ctx.setLineDash([]);
      } else {
        ctx.fillStyle = colorOf(n); ctx.fill();
      }
      const glyph = GLYPH[n.role] ?? GLYPH[n.kind];
      if (glyph) {
        const k = (r * 1.15) / 256;
        ctx.save();
        ctx.translate(n.x - 128 * k, n.y - 128 * k); ctx.scale(k, k);
        ctx.fillStyle = (n.held === false && n.role !== "left") || n.kind === "unknown" ? colorOf(n) : colors.card; ctx.fill(glyph);
        ctx.restore();
        outline(ctx, n.role === "left" ? "left" : n.kind, n.x, n.y, r);
      }
      if (n.id === focusId) { ctx.strokeStyle = colors.fg; ctx.lineWidth = 4 / scale; ctx.stroke(); }
      if (n.rank) {           // the same number as in the list beside the picture
        ctx.beginPath(); ctx.arc(n.x + r, n.y - r, 9, 0, 2 * Math.PI); ctx.fillStyle = colors.fg; ctx.fill();
        ctx.font = `700 11px ${font}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = colors.card; ctx.fillText(String(n.rank), n.x + r, n.y - r + 0.5);
      }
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
      if (fixed || scale > (leaf ? 1.1 : 0.45) || n.id === focusId || (chosen() && lit(n.id)) || n.degree >= 6) {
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
    // One band for each step, so the picture reads from left to right.
    fg.onRenderFramePre((ctx) => {
      const { nodes } = fg.graphData();
      if (!nodes.length || !columnLabel) return;
      const xs = [...new Set(nodes.map((n) => n.fx))].sort((a, b) => a - b), ys = nodes.map((n) => n.fy), top = Math.min(...ys) - 78, bottom = Math.max(...ys) + 66;
      xs.forEach((x, i) => {
        if (i % 2 === 0) { ctx.fillStyle = withAlpha(colors.raised, 0.75); ctx.beginPath(); ctx.roundRect(x - 100, top, 200, bottom - top, 14); ctx.fill(); }
        ctx.font = `600 12px ${font}`; ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillStyle = colors.muted; ctx.fillText(columnLabel(i), x, top + 10);
      });
    });
    fg.linkCanvasObjectMode(() => "after").linkCanvasObject((l, ctx) => {
      const { source: a, target: b } = l;
      if (typeof a !== "object" || typeof b !== "object") return;
      // The middle of the drawn curve: force-graph bends a line sideways by half its curvature.
      const mx = (a.x + b.x) / 2 + (l.curve * (b.y - a.y)) / 2, my = (a.y + b.y) / 2 - (l.curve * (b.x - a.x)) / 2;
      const lines = linkLabel(l);
      ctx.font = `600 11px ${font}`;
      const w = Math.max(...lines.map((x) => ctx.measureText(x).width)) + 6;
      ctx.globalAlpha = !hover || touches(l) ? 1 : 0.2;
      ctx.fillStyle = colors.card; ctx.strokeStyle = moneyColor(l); ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.roundRect(mx - w / 2 - 3, my - 15, w + 6, 29, 9); ctx.fill(); ctx.stroke();
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      lines.forEach((x, i) => { ctx.font = `${i ? 400 : 600} 11px ${font}`; ctx.fillStyle = i ? colors.muted : colors.fg; ctx.fillText(x, mx, my - 6 + i * 12); });
      ctx.globalAlpha = 1;
    });
  } else {
    fg.d3Force("x", forceX(0).strength(0.13)).d3Force("y", forceY(0).strength(0.16));
    fg.d3Force("charge").strength(-480);
    fg.d3Force("link").distance(110);
    fg.d3Force("apart", forceCollide((n) => radius(n) + 16));
    // What a line means, written on the lines of the chosen item.
    fg.linkCanvasObjectMode(() => "after").linkCanvasObject((l, ctx, scale) => {
      const { source: a, target: b } = l;
      if (!touches(l) || typeof a !== "object" || Math.hypot(a.x - b.x, a.y - b.y) * scale < 90) return;
      const c = chosen(), text = linkLabel(l, adj.get(c)?.size > 6), size = 11 / scale;       // around a busy item, only the number of calls
      if (!text) return;
      const [from, to] = a.id === c ? [a, b] : [b, a], x = from.x + (to.x - from.x) * 0.55, y = from.y + (to.y - from.y) * 0.55;
      ctx.font = `600 ${size}px ${font}`;
      const w = ctx.measureText(text).width + size;
      ctx.fillStyle = colors.card; ctx.beginPath(); ctx.roundRect(x - w / 2, y - size * 0.85, w, size * 1.7, size); ctx.fill();
      ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = colors.line[l.kind]?.[1] ?? colors.fg; ctx.fillText(text, x, y);
    });
  }

  const unfocus = () => { focusId = null; };         // its details were closed: everything is shown again
  addEventListener("panelclosed", unfocus);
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
    focus(id) {
      focusId = id;
      const n = !fixed && fg.graphData().nodes.find((x) => x.id === id);
      if (n && Number.isFinite(n.x)) fg.centerAt(n.x, n.y, still() ? 0 : 400);
    },
    refreshTheme,
    zoomToFit: fit,
    destroy() { clearInterval(playing); ro.disconnect(); removeEventListener("panelclosed", unfocus); fg._destructor?.(); },
  };
}
