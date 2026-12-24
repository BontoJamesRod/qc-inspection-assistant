// Shows a page of a document as it really looks, with the rule marked on it.
import { h, send } from "./dom.js";

export function viewer() {
  const name = h("strong"), where = h("span"), sheet = h("div", { class: "sheet", tabindex: 0, "aria-label": "Document page" });
  const turn = (by, label, sign) => h("button", { class: "turn", "aria-label": label, onclick: () => show({ source: now.source, page: now.page + by, text: now.text, home: now.home }) }, sign);
  const back = turn(-1, "Previous page", "\u2039"), next = turn(1, "Next page", "\u203a");
  const el = h("section", { class: "viewer", "aria-label": "Document", hidden: true, onkeydown: (e) => { if (e.key === "Escape") el.classList.remove("open"); } },
    h("header", {}, name, h("span", { class: "row" }, back, where, next, h("button", { class: "close", onclick: () => el.classList.remove("open") }, "Close"))), sheet);
  let now = null, latest = 0;

  async function show(place, open = false) {
    const mine = ++latest;
    // home = the page the rule is on. Other pages of the same document are shown without marks.
    now = { home: place.page, ...place };
    el.hidden = false;
    if (open) el.classList.add("open");
    name.textContent = now.source;
    where.textContent = `Page ${now.page}`;
    const wanted = now.page === now.home ? now.text || "" : "";
    try {
      const { pages, boxes } = await send("POST", "/api/find", { source: now.source, page: now.page, text: wanted });
      if (mine !== latest) return;
      where.textContent = `Page ${now.page} of ${pages}`;
      back.disabled = now.page <= 1;
      next.disabled = now.page >= pages;
      const image = h("img", { src: `/api/documents/${encodeURIComponent(now.source)}/pages/${now.page}`, alt: `Page ${now.page} of ${now.source}` });
      const marks = boxes.map((b) => h("i", { style: { left: `${b.left - 0.4}%`, top: `${b.top - 0.25}%`, width: `${b.width + 0.8}%`, height: `${b.height + 0.5}%` } }));
      image.addEventListener("load", () => marks[0]?.scrollIntoView({ block: "nearest" }));
      sheet.replaceChildren(...(wanted && !boxes.length ? [h("p", { class: "care" }, "The rule is on this page, but it can't be marked here.")] : []), h("div", { class: "paper" }, image, marks));
    } catch (e) {
      if (mine !== latest) return;
      back.disabled = next.disabled = true;
      sheet.replaceChildren(h("p", { class: "care" }, e.message));
    }
  }
  return { el, show, hide: () => { latest++; el.hidden = true; el.classList.remove("open"); } };
}
