// Which page to show. The address after # says it, so Back, reload and bookmarks work.
import { askPage } from "./ask.js";
import { h, showProblem } from "./dom.js";
import { documentPage, documentsPage } from "./documents.js";
import { inspectionPage, listPage } from "./inspections.js";

const main = document.getElementById("main");
const TITLES = { inspections: "Inspections", ask: "Ask", documents: "Documents" };
let latest = 0;

async function open() {
  const mine = ++latest;
  const [, page = "inspections", ...rest] = location.hash.split("/");
  const name = TITLES[page] ? page : "inspections";
  document.querySelectorAll("dialog").forEach((d) => d.close());
  document.querySelectorAll(".links a").forEach((a) => (a.hash === `#/${name}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  document.title = `${TITLES[name]} - QC Inspection Assistant`;
  showProblem("");
  const part = h("div", { style: { display: "contents" } });            // a slow page can't draw over a newer one
  try {
    if (name === "ask") await askPage(part);
    else if (name === "documents" && rest[0]) documentPage(part, decodeURIComponent(rest[0]), rest[1], decodeURIComponent(rest.slice(2).join("/")));
    else if (name === "documents") await documentsPage(part);
    else if (rest[0]) await inspectionPage(part, Number(rest[0]) || 0);
    else await listPage(part);
  } catch (e) {
    if (mine !== latest) return;
    showProblem(e.message);
    part.replaceChildren(h("div", { class: "body" }, h("a", { href: "#/inspections" }, "All inspections")));
  }
  if (mine !== latest) return;
  main.replaceChildren(part);
  scrollTo(0, 0);
  if (document.activeElement === document.body && performance.now() > 3000) main.focus({ preventScroll: true });
}
addEventListener("hashchange", open);
open();
