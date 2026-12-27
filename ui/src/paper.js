// The officer's check of a scanned paper: the picture beside the text that was read from it.
import { api, btn, fileName, h, heading, still, toast } from "./api.js";
import { t } from "./strings.js";

export async function paperView(main, app, { file, page }) {
  const base = `/cases/${app.case.id}/files/${file}/ocr`;
  const p = await api(base + (page ? `?page=${page}` : ""));
  const spot = h("span", { class: "spot", hidden: true });
  const picture = h("div", { class: "paper-picture", tabindex: "0", role: "region", "aria-label": t("paperOriginal") },
    h("div", { class: "paper-sheet" }, h("img", { src: `/api${base}/${p.page}/image`, alt: `${fileName(p.path)}, ${t("page", { n: p.page })}` }), spot));
  const show = (b) => {
    spot.hidden = !b;
    if (!b) return;
    Object.assign(spot.style, { left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${(b[2] - b[0]) * 100}%`, height: `${(b[3] - b[1]) * 100}%` });
    spot.scrollIntoView({ block: "center", inline: "center", behavior: still() ? "auto" : "smooth" });
  };

  const wide = Math.max(1, ...p.rows.map((r) => r.length)), boxes = [];
  const cell = (c, row, i, r) => {
    const box = h("input", { class: `text-input${c.low ? " low" : ""}`, value: c.t, maxlength: "500", autocomplete: "off", spellcheck: "false", "aria-label": `${t("row", { n: row + 1 })}, ${i + 1}${c.low ? `: ${t("paperLook")}` : ""}` });
    boxes.push({ box, row, cell: i, was: c.t, low: c.low });
    box.addEventListener("focus", () => show(c.b ?? r.find((x) => x.b)?.b));
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); next(); } });
    return h("td", { colspan: i === r.length - 1 && r.length < wide ? String(wide - i) : null }, box);
  };
  const lines = p.rows.map((r, n) => h("tr", {}, h("th", { scope: "row", class: "caption-2 muted" }, String(n + 1)), r.map((c, i) => cell(c, n, i, r))));
  const doubtful = boxes.filter((b) => b.low);
  // Enter and the button go from one marked value to the next.
  function next() {
    const at = boxes.findIndex((b) => b.box === document.activeElement);
    const to = doubtful.find((b) => boxes.indexOf(b) > at) ?? doubtful[0];
    to?.box.focus();
    to?.box.select();
  }
  async function save() {
    await api(`${base}/${p.page}`, { method: "PUT", body: boxes.filter((b) => b.box.value.trim() !== b.was).map((b) => ({ row: b.row, cell: b.cell, text: b.box.value })) });
    const left = p.waits.filter((n) => n !== p.page);
    if (left.length) return app.go("paper", { file, page: left[0] });
    await app.go("files");
    toast(t("paperDone"));
  }
  const turn = (n) => btn(t("page", { n }), () => app.go("paper", { file, page: n }), { kind: n === p.page ? "btn-primary" : "" });
  const around = [...new Set([1, p.page - 1, p.page, p.page + 1, p.pages])].filter((n) => n >= 1 && n <= p.pages);
  main.replaceChildren(heading(t("paperTitle"), btn(t("back"), () => app.go("files")), btn(t("paperSave"), save, { kind: "btn-primary" })),
    h("p", { class: "view-sub muted" }, `${p.path}. ${t("paperOcr", { n: p.confidence })}`),
    h("div", { class: "paper" }, picture, h("div", { class: "paper-text" },
      h("p", {}, !p.rows.length ? t("paperEmpty") : doubtful.length ? t("paperHint", { n: doubtful.length }) : t("paperFine")),
      h("div", { class: "paper-tools" }, doubtful.length > 0 && btn(t("paperNext"), next), p.pages > 1 && around.map(turn)),
      h("table", { class: "ocr" }, h("tbody", {}, lines)))));
  main.addEventListener("focusout", (e) => { if (!main.contains(e.relatedTarget)) spot.hidden = true; });
}
