// The documents: add, open, remove.
import { dialog, get, h, request, send, showProblem } from "./dom.js";
import { viewer } from "./viewer.js";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
function note(r) {
  return [`Added ${r.source} (${plural(r.pages, "page")}).`,
    r.scanned && `Read from a scan: ${plural(r.scanned, "page")}. Check important numbers against the original.`,
    r.unclear && `${plural(r.unclear, "piece")} of text couldn't be read clearly.`,
    r.skipped && `Skipped because nothing could be read: ${plural(r.skipped, "page")}.`].filter(Boolean).join(" ");
}

export async function documentsPage(main) {
  const [setup, first] = await Promise.all([get("/api/setup"), get("/api/documents")]);
  let documents = first, busy = false;
  const messages = h("div", { role: "status", style: { display: "flex", flexDirection: "column", gap: "8px", marginBottom: "16px" } });
  const panel = h("div", { class: "panel" });
  const picker = h("input", { type: "file", accept: ".pdf,application/pdf", multiple: true, hidden: true, onchange: () => add([...picker.files]) });
  const button = h("button", { class: "primary", onclick: () => picker.click() }, "Add PDF");

  async function add(files) {
    if (busy || !files.length) return;
    busy = button.disabled = true;
    const done = [];
    for (const f of files) {                                  // one bad file doesn't stop the others
      const text = h("p", { class: "muted" }, `Reading ${f.name}`);
      messages.replaceChildren(...done, text);
      const watch = setInterval(async () => {
        const r = await get("/api/documents/reading").catch(() => null);
        if (r?.total) text.textContent = `Reading ${f.name}: scanned page ${r.done} of ${r.total}`;
      }, 1500);
      try {
        if (f.size > setup.max_mb * 1e6) throw new Error(`${f.name} is over ${setup.max_mb} MB.`);
        done.push(h("p", {}, note(await (await request("PUT", `/api/documents?${new URLSearchParams({ name: f.name })}`, f, true)).json())));
      } catch (e) { done.push(h("p", { class: "error" }, e.message)); }
      clearInterval(watch);
    }
    messages.replaceChildren(...done);
    picker.value = "";
    busy = button.disabled = false;
    await reload();
  }
  async function reload() {
    try { documents = await get("/api/documents"); draw(); } catch (e) { showProblem(e.message); }
  }
  function draw() {
    panel.replaceChildren(documents.length ? h("table", { class: "stack" },
      h("thead", {}, h("tr", {}, ["File", "Kind"].map((n) => h("th", { scope: "col" }, n)), h("th", { scope: "col", class: "num" }, "Pages"), h("th", { scope: "col" }, h("span", { hidden: true }, "Actions")))),
      h("tbody", {}, documents.map((d) => h("tr", {},
        h("td", { class: "strong", style: { overflowWrap: "anywhere" } }, h("a", { href: `#/documents/${encodeURIComponent(d.name)}/1/` }, d.name)),
        h("td", {}, d.mine ? "Yours" : "Fictional sample", d.scanned && ", scanned"), h("td", { class: "num", "data-label": "Pages" }, d.pages ?? "Can't be opened"),
        h("td", { class: "num" }, d.mine && h("button", { class: "link", "aria-label": `Remove ${d.name}`, onclick: () => dialog("Remove this document?", h("p", {}, `This deletes the app's copy of ${d.name}. Your original file stays where it is.`), "Remove document", async () => {
          await send("DELETE", `/api/documents/${encodeURIComponent(d.name)}`, {}); messages.replaceChildren(); await reload();
        }, "danger") }, "Remove")))))) : h("div", { class: "empty" }, h("p", {}, "There are no documents yet. Add a PDF to start.")));
  }
  main.replaceChildren(h("header", { class: "head" }, h("div", {}, h("h1", {}, "Documents"), h("p", { class: "muted", style: { marginTop: "4px" } }, "Answers come only from these files. They stay on this computer.")), h("div", {}, picker, button)),
    h("div", { class: "body" }, messages, panel, h("p", { class: "muted", style: { marginTop: "12px" } }, `PDF files up to ${setup.max_mb} MB each, with up to ${setup.max_scanned} scanned pages.`)));
  draw();
}

export function documentPage(main, source, page, text) {
  const v = viewer();
  v.el.classList.add("whole");
  main.replaceChildren(h("header", { class: "head bar" }, h("button", { class: "link", onclick: () => history.back() }, "Back")), v.el);
  v.show({ source, page: Number(page) || 1, text });
}
