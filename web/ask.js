// Questions on the left, the real page of the document on the right.
import { capital, dialog, download, field, formatted, get, h, request, select, send, showProblem } from "./dom.js";
import { defectDialog, editDialog, resultPanel } from "./inspections.js";
import { viewer } from "./viewer.js";

const EXAMPLES = ["How many units do I check for a lot of 600?", "A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?", "What counts as a broken seam?"];
const KEY = "conversation";
let messages = [];
try { messages = JSON.parse(sessionStorage.getItem(KEY)) || []; } catch { /* starts empty */ }
let waiting = null;            // the question that is being answered; it survives a visit to another page
let failed = "";               // a question without an answer goes back into the box
let searchIn = "";
let redraw = () => {};

const keep = () => { try { sessionStorage.setItem(KEY, JSON.stringify(messages)); } catch { /* full: the chat still works until the page is closed */ } };

// The last question that got a reply, as it was understood, for follow-ups like "And for 2,000?"
function previous() {
  const replies = messages.filter((m) => m.role === "assistant" && m.mode !== "error");
  if (!replies.length) return null;
  const last = replies.at(-1), verdict = replies.filter((m) => m.record?.result).at(-1);
  return { question: last.understood, answer: last.content, last_verdict: verdict ? verdict.understood : null };
}

async function ask(question) {
  if (waiting || !question.trim()) return;
  waiting = question.trim();
  showProblem("");
  redraw(true);
  try {
    const answer = await send("POST", "/api/ask", { question: waiting, previous: previous(), source: searchIn || null });
    messages.push({ role: "user", content: waiting }, answer);
    keep();
  } catch (e) { showProblem(e.message); failed = waiting; }
  waiting = null;
  redraw(true);
}

function answerCard(m, page) {
  const show = (place) => h("button", { class: "link only-small", onclick: () => page.show(place, true) }, "Show the page");
  const parts = [];
  if (m.understood !== m.question) parts.push(h("p", { class: "muted" }, `Read as: ${m.understood}`));
  if (m.record) {
    parts.push(h("div", { class: "panel" }, resultPanel(m.record.result ? (m.word === "NOT FINAL" ? "NOT FINAL" : m.record.result) : "PLAN",
      { PASS: "Pass", FAIL: "Fail", "NOT FINAL": "Not final" }[m.word] || m.word, m.why, m.record.levels, m.record.source, m.record.warnings)));
  } else {
    const rule = m.closest;
    if (rule) {
      parts.push(h("p", { class: "muted" }, `From ${rule.source}, page ${rule.page}`), h("blockquote", { class: "quote", style: { margin: 0 } }, rule.text), show(rule),
        h("p", { class: "muted" }, "Explanation written by AI. If it is different from the rule, follow the rule."));
    }
    parts.push(formatted(m.shown || m.content), m.warnings.map((w) => h("p", { class: "care" }, w)));
    const places = m.sources.filter((s) => !rule || s.source !== rule.source || s.page !== rule.page);
    if (places.length) parts.push(h("div", { class: "places" }, h("span", { class: "muted" }, "Also searched"),
      places.map((s) => h("button", { class: "link", onclick: () => page.show({ source: s.source, page: s.page, text: "" }, true) }, `${s.source}, page ${s.page}`))));
  }
  if (m.mode !== "error") {
    const wrong = h("button", { disabled: m.reported, onclick: async () => {
      try {
        await send("POST", "/api/feedback", { rating: "down", question: m.question, understood: m.understood, answer: m.content, sources: m.sources.map((s) => `${s.source} p.${s.page}`), settings: m.settings });
        m.reported = true; keep(); wrong.disabled = true; wrong.textContent = "Reported, thank you";
      } catch (e) { showProblem(e.message); }
    } }, m.reported ? "Reported, thank you" : "Report a wrong answer");
    const aql = (level) => Number(m.record.levels.find((l) => l.level === level).aql);
    parts.push(h("div", { class: "row" },
      m.closest && /\b(critical|major|minor)\b/i.test(m.closest.text) && h("button", { onclick: () => defectDialog({ rule: m.closest }) }, "Log this defect"),
      m.record && !m.record.result && h("button", { onclick: () => editDialog(null, null, { lot_size: m.record.lot_size, level: m.record.level, major_aql: aql("major"), minor_aql: aql("minor") }) }, "Start an inspection"),
      wrong));
  }
  return h("article", { class: "panel answer" }, h("h2", {}, m.question), h("div", { class: "inside" }, parts));
}

export async function askPage(main) {
  const documents = await get("/api/documents");
  if (!documents.some((d) => d.name === searchIn)) searchIn = "";
  const page = viewer();
  const box = h("input", { id: "question", autocomplete: "off", maxlength: 2000 });
  const button = h("button", { class: "primary", type: "submit" }, "Ask");
  const answers = h("div", { class: "answers", "aria-live": "polite" });
  const tools = h("div", { class: "row" },
    h("button", { class: "link", onclick: async () => {
      try { download(await (await request("POST", "/api/chat.md", { messages })).blob(), `qc_chat_${new Date().toLocaleDateString("sv")}.md`); } catch (e) { showProblem(e.message); }
    } }, "Save chat"),
    h("button", { class: "link", onclick: () => dialog("Clear this chat?", h("p", {}, "The questions and answers on this page will be deleted."), "Clear chat", () => { messages = []; keep(); page.hide(); redraw(); }, "danger") }, "Clear chat"));

  redraw = (scroll = false) => {
    if (!answers.isConnected && scroll) return;                       // another page is open; the answer is saved
    const cards = messages.filter((m) => m.role === "assistant").map((m) => answerCard(m, page));
    if (waiting) cards.push(h("article", { class: "panel answer" }, h("h2", {}, waiting), h("div", { class: "inside" }, h("p", {}, "Finding the answer. This can take half a minute."))));
    answers.replaceChildren(...(cards.length ? cards : [h("p", {}, "Ask about sample sizes, defects or inspection rules. Every answer shows the page it comes from."),
      h("div", { class: "examples" }, EXAMPLES.map((e) => h("button", { onclick: () => ask(e) }, e)))]));
    tools.hidden = !messages.length || Boolean(waiting);
    box.disabled = button.disabled = Boolean(waiting);
    if (failed && !box.value) { box.value = failed; failed = ""; }
    const last = messages.at(-1);
    if (last?.show && !waiting) page.show(last.show); else if (!waiting) page.hide();
    if (scroll) {
      cards.at(-1)?.scrollIntoView({ block: "start" });
      if (!waiting) box.focus({ preventScroll: true });
    }
  };
  main.replaceChildren(h("div", { class: "ask" }, h("section", { class: "talk" },
    h("header", { class: "head" }, h("h1", {}, "Ask your documents"), tools), answers,
    h("form", { class: "asking", onsubmit: (e) => { e.preventDefault(); const q = box.value; if (!q.trim()) return; box.value = ""; ask(q); } },
      h("label", { for: "question", class: "strong" }, "Your question"), h("div", {}, box, button),
      h("div", { style: { alignItems: "center", flexWrap: "wrap" } }, h("label", { for: "search-in", class: "muted" }, "Search in"),
        select([{ value: "", text: "All documents" }, ...documents.map((d) => d.name)], searchIn, { id: "search-in", onchange: (e) => { searchIn = e.target.value; } })))), page.el));
  redraw();
  if (messages.length) setTimeout(() => answers.lastElementChild?.scrollIntoView({ block: "start" }), 50);
}
