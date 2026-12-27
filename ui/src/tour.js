// The guided tour: opens at a person's first sign-in, and again from the menu. It names the parts of the app one by one.
import { api, btn, h } from "./api.js";
import { icon } from "./icons.js";
import { t } from "./strings.js";

const IO = ["cases", "files", "ask", "trail", "graph", "matches", "documents", "tour"], ADMIN = ["users", "audit", "settings", "model", "tour"];

// walk: also open each page behind the card. Only the demo does, because opening a real case is written in the audit log.
export async function startTour(app, user, walk) {
  if (document.querySelector(".tour")) return;
  const steps = user.role === "ADMIN" ? ADMIN : IO;
  let at = 0;
  const hole = h("div", { class: "tour-hole" }), pic = h("div", { class: "tour-icon" }), count = h("p", { class: "caption-2 muted" });
  const title = h("h2", { class: "title-2", id: "tour-title" }), text = h("p", {});
  const box = h("dialog", { class: "tour", "aria-labelledby": "tour-title" });
  const skip = btn(t("tourSkip"), () => box.close(), { kind: "btn-quiet" }), back = btn(t("tourBack"), () => show(at - 1));
  const next = btn(t("tourNext"), () => (at === steps.length - 1 ? box.close() : show(at + 1)), { kind: "btn-primary" });
  const card = h("div", { class: "tour-card card" }, h("div", { "aria-live": "polite" }, pic, title, text), h("div", { class: "tour-foot" }, count, skip, back, next));
  box.append(hole, card);

  // The card sits beside what it describes, or in the middle when that is not on screen, as before the first case is opened.
  function place() {
    const step = steps[at];
    const target = document.querySelector(step === "cases" ? "#main .view-actions" : `#sidebar [data-view="${step}"]`);
    target?.scrollIntoView({ block: "nearest" });
    const r = target?.getBoundingClientRect(), w = card.offsetWidth, tall = card.offsetHeight, gap = 16;
    box.classList.toggle("tour-middle", !r);
    if (!r) { hole.style.cssText = ""; card.style.cssText = `left:${(innerWidth - w) / 2}px;top:${(innerHeight - tall) / 2}px`; return; }
    hole.style.cssText = `left:${r.left - 4}px;top:${r.top - 4}px;width:${r.width + 8}px;height:${r.height + 8}px`;
    const beside = r.right + gap + w + gap <= innerWidth;
    const x = beside ? r.right + gap : r.right - w, y = beside ? r.top : r.bottom + gap;
    card.style.cssText = `left:${Math.max(gap, Math.min(x, innerWidth - w - gap))}px;top:${Math.max(gap, Math.min(y, innerHeight - tall - gap))}px`;
  }
  async function show(i) {
    at = i;
    const step = steps[i], last = i === steps.length - 1;
    pic.replaceChildren(icon({ cases: "folder", tour: "question" }[step] ?? step));
    title.textContent = t(step === "users" ? "officers" : step === "tour" ? "tourEnd" : step);
    text.textContent = t("tour." + step);
    count.textContent = t("tourStep", { n: i + 1, all: steps.length });
    back.hidden = i === 0; skip.hidden = last;
    next.textContent = t(last ? "tourDone" : "tourNext");
    if (box.open) next.focus();
    place();
    if (!walk || last) return;
    try {
      if (i > 0 && user.role === "IO" && !app.case) {
        const cases = await api("/cases");
        if (cases.length && at === i && box.open) await app.openCase(cases.reduce((a, b) => (b.files > a.files ? b : a)).id);        // the fullest one, so no page is empty
      }
      if (at === i && box.open && (i === 0 || user.role === "ADMIN" || app.case)) await app.go(step);
    } catch { /* the page shows its own message; the tour goes on */ }
    if (at === i && box.open) place();
  }
  addEventListener("resize", place);
  box.addEventListener("close", () => {
    removeEventListener("resize", place);
    box.remove();
    if (document.activeElement === document.body) document.getElementById("main").focus();
    if (!user.toured) { user.toured = true; api("/toured", { method: "POST" }).catch(() => {}); }        // not saved: it opens once more next time
  });
  document.body.append(box);
  box.showModal();
  await show(0);
}
