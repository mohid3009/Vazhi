// The document an item is in, opened at the row that mentions it. Used by the case graph and the money trail.
import { act, api, btn, fileName, h, select } from "./api.js";
import { t } from "./strings.js";

/** about: { kind, value } for an item, or { files: Map(file -> "page:row,page:row") } for rows already known. */
export async function preview(base, box, about, file, at = 0) {
  const known = about.files, now = file ?? known?.keys().next().value;
  const what = known ? { rows: known.get(now) } : { kind: about.kind, value: about.value };
  const p = await api(`${base}/${known ? "preview-rows" : "preview"}?${new URLSearchParams({ ...what, at, ...(now && { file: now }) })}`);
  if (!box.isConnected) return;
  const files = known ? [...known].map(([f, rows]) => ({ file: f, n: rows.split(",").length })) : p.files;
  const go = (f, i) => act(null, () => preview(base, box, about, f, i));
  const pick = files.length > 1 ? select("file", files.map((f) => [f.file, `${fileName(f.file)} (${f.n})`]), { "aria-label": t("document"), onchange: (e) => go(e.target.value, 0) }) : h("p", { class: "body-5" }, fileName(p.file));
  if (pick.options) pick.value = p.file;
  const wide = Math.max(1, ...p.rows.map((r) => r.cells.length));
  const line = (r) => h("tr", { class: [r.hit && "hit", r.row_no === p.heading && "head"].filter(Boolean).join(" ") || null }, h("th", { scope: "row" }, String(r.row_no ?? "")),
    r.cells.map((c, i) => h("td", { colspan: i === r.cells.length - 1 && r.cells.length < wide ? String(wide - i) : null }, c)));
  const mark = known ? { rows: what.rows } : { value: what.value };
  const image = () => h("img", { class: "page", src: `/api${base}/page-image?${new URLSearchParams({ file: p.file, page: p.page, ...mark })}`, alt: `${fileName(p.file)}, ${t("page", { n: p.page })}` });
  const sheet = () => h("div", { class: "sheet", tabindex: "0", role: "region", "aria-label": fileName(p.file) }, h("table", { class: "caption-2" }, h("tbody", {}, p.rows.map(line))));
  box.replaceChildren(h("h3", { class: "title-4" }, t("document")), pick,
    p.changed ? h("p", { class: "warn" }, t("previewChanged")) : p.pdf && p.page ? image() : sheet(),
    h("div", { class: "preview-foot caption-2 muted" }, h("span", {}, t("mentions", { n: p.total })), at > 0 && btn(t("firstMention"), () => go(p.file, 0), { kind: "btn-quiet" }), p.next != null && btn(t("nextMention"), () => go(p.file, p.next), { kind: "btn-quiet" })));
  box.querySelector(".hit")?.scrollIntoView({ block: "nearest" });
}
