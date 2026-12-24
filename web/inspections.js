// The list of inspections, and the page of one inspection.
import { capital, day, dialog, field, get, h, number, request, download, select, send, showProblem, units } from "./dom.js";

const WORDS = { PASS: "Pass", FAIL: "Fail", "NOT FINAL": "In progress" };
const total = (i, level) => i.levels.find((l) => l.level === level).found;

export async function listPage(main) {
  const [all, setup] = await Promise.all([get("/api/inspections"), get("/api/setup")]);
  const search = h("input", { type: "search", oninput: draw });
  const result = select([{ value: "", text: "All results" }, ...Object.entries(WORDS).map(([value, text]) => ({ value, text }))], "", { onchange: draw });
  const panel = h("div", { class: "panel" });
  const start = () => editDialog(setup);

  function draw() {
    const wanted = search.value.trim().toLowerCase();
    const shown = all.filter((i) => (!result.value || i.result === result.value) && `${i.reference} ${i.product}`.toLowerCase().includes(wanted));
    if (!all.length) {
      panel.replaceChildren(h("div", { class: "empty" }, h("h2", {}, "No inspections yet"),
        h("p", {}, "Start one with the lot size. You get the sample size and the limits, then log defects as you find them."),
        h("button", { class: "primary", onclick: start }, "New inspection")));
      return;
    }
    panel.replaceChildren(shown.length ? h("div", { class: "scroll" }, h("table", { class: "stack" },
      h("thead", {}, h("tr", {}, [["Order"], ["Product"], ["Lot size", 1], ["Units checked", 1], ["Critical / major / minor", 1], ["Result"], ["Date"]]
        .map(([name, right]) => h("th", { scope: "col", class: right && "num" }, name)))),
      h("tbody", {}, shown.map((i) => h("tr", {},
        h("td", { class: "strong" }, h("a", { href: `#/inspections/${i.id}` }, i.reference)),
        h("td", { class: "wide" }, i.product),
        h("td", { class: "num", "data-label": "Lot" }, number(i.lot_size)),
        h("td", { class: "num", "data-label": "Checked" }, `${number(i.units_checked)} of ${number(i.sample_size)}`),
        h("td", { class: "num", "data-label": "Critical / major / minor" }, ["critical", "major", "minor"].map((l) => number(total(i, l))).join(" / ")),
        h("td", {}, h("span", { class: `chip ${i.result}` }, WORDS[i.result])),
        h("td", {}, day(i.day))))))) : h("div", { class: "empty" }, h("p", {}, "No inspection matches this search.")));
  }
  main.replaceChildren(
    h("header", { class: "head" }, h("h1", {}, "Inspections"), all.length > 0 && h("button", { class: "primary", onclick: start }, "New inspection")),
    h("div", { class: "body" }, all.length > 0 && h("div", { class: "row", style: { marginBottom: "16px", alignItems: "flex-end" } },
      h("div", { style: { flex: "0 1 320px" } }, field("Search order or product", search)), field("Result", result)), panel));
  draw();
}

// New inspection, or changing one. Shows the sample while the numbers are typed.
export async function editDialog(setup, old = null, start = {}, saved = null) {
  setup ||= await get("/api/setup");
  const v = { reference: "", product: "", inspector: localStorage.getItem("inspector") || "", day: setup.today, lot_size: "", level: "II", major_aql: 2.5, minor_aql: 4, ...start, ...old };
  const text = (key, props = {}) => h("input", { value: v[key], autocomplete: "off", ...props });
  const inputs = {
    reference: text("reference", { maxlength: 200 }), product: text("product", { maxlength: 200 }), inspector: text("inspector", { maxlength: 100 }),
    day: text("day", { type: "date" }), lot_size: text("lot_size", { inputmode: "numeric", oninput: plan }), level: select(setup.levels, v.level, { onchange: plan }),
    major_aql: select(setup.aqls, v.major_aql, { onchange: plan }), minor_aql: select(setup.aqls, v.minor_aql, { onchange: plan }),
  };
  const sample = h("p", { "aria-live": "polite" });
  const lot = () => (/^\d{1,3}([, ]?\d{3})*$|^\d+$/.test(inputs.lot_size.value.trim()) ? Number(inputs.lot_size.value.replace(/[, ]/g, "")) : null);
  let latest = 0;
  async function plan() {
    const mine = ++latest;
    let words = "Enter the lot size to see how many units to check.";
    if (lot()) {
      try {
        const p = await get(`/api/plan?${new URLSearchParams({ lot_size: lot(), level: inputs.level.value, major_aql: inputs.major_aql.value, minor_aql: inputs.minor_aql.value })}`);
        words = `Check ${units(p.sample_size)}. Accept up to ${p.critical.accept} critical, ${p.major.accept} major and ${p.minor.accept} minor.`
          + (p.from_guide ? "" : " These limits come from a general AQL table, not from your company's guide.");
      } catch (e) { words = e.message; }
    }
    if (mine === latest) sample.textContent = words;
  }
  dialog(old ? "Change inspection" : "New inspection", [
    h("div", { class: "grid" }, field("Order reference", inputs.reference), field("Product (optional)", inputs.product)),
    h("div", { class: "grid" }, field("Lot size, units in the whole order", inputs.lot_size), field("Inspection level, normally II", inputs.level)),
    h("div", { class: "grid" }, field("AQL for major defects", inputs.major_aql), field("AQL for minor defects", inputs.minor_aql)),
    sample,
    h("div", { class: "grid" }, field("Inspector (optional)", inputs.inspector), field("Inspection date", inputs.day)),
  ], old ? "Save changes" : "Start inspection", async () => {
    if (!inputs.reference.value.trim()) throw new Error("Enter the order reference.");
    if (!lot()) throw new Error("Enter the lot size as a whole number, like 2000.");
    const values = { lot_size: lot(), level: inputs.level.value, major_aql: Number(inputs.major_aql.value), minor_aql: Number(inputs.minor_aql.value) };
    for (const key of ["reference", "product", "inspector", "day"]) values[key] = inputs[key].value;
    localStorage.setItem("inspector", values.inspector);
    const i = await send(old ? "PATCH" : "POST", old ? `/api/inspections/${old.id}` : "/api/inspections", values);
    if (saved) saved(i); else location.hash = `#/inspections/${i.id}`;
  });
  plan();
}

// The verdict and the limits. Also used for a calculation on the Ask page.
export function resultPanel(result, word, why, levels, source, warnings) {
  return [
    h("div", { class: `verdict ${result}`, "aria-live": "polite" }, h("strong", {}, word), h("span", {}, why)),
    h("div", { class: "limits" }, levels.map((l) => {
      const judged = l.found !== undefined, known = l.given !== false, over = judged && !l.ok, left = l.accept - l.found;
      const cells = l.accept + 1 + Math.max(1, Math.min(judged ? left * -1 : 1, 4));
      return h("section", { class: `limit${over ? " over" : ""}` },
        h("div", {}, h("h3", {}, capital(l.level)), h("span", { class: "note" }, !judged ? `AQL ${l.aql}` : !known ? "Not given" : over ? "Over the limit" : l.accept === 0 ? "None allowed" : left === 0 ? "At the limit" : `${number(left)} more allowed`)),
        judged && h("div", { class: "cells", "aria-hidden": "true" }, Array.from({ length: cells - 1 }, (_, n) => h("i", { class: `${n + 1 > l.accept ? "no" : ""} ${known && n < l.found ? "on" : ""}` }))),
        h("div", {}, judged && h("span", {}, "Found", h("b", {}, known ? number(l.found) : "?")), h("span", {}, "Accept up to", h("b", {}, number(l.accept)))),
        new Set(levels.map((x) => x.sample)).size > 1 && h("div", {}, `Count ${l.level} defects in ${units(l.sample)} only`));
    })),
    h("div", { class: "source" }, warnings.map((w) => h("p", { class: "care" }, w)), h("p", {}, `Limits from ${source}. Calculated from the table, not by AI.`)),
  ];
}

function why(i) {
  if (i.result === "FAIL") return `Too many ${i.failed_levels.join(" and ")} defects`;
  if (i.result === "PASS") return "All defects are within the limits";
  return i.units_checked ? `Within the limits so far. Check ${number(i.left)} more ${i.left === 1 ? "unit" : "units"}.` : `Check ${units(i.sample_size)} from different cartons.`;
}

export async function inspectionPage(main, id) {
  let i = await get(`/api/inspections/${id}`);
  // Changes go one after the other, so an early answer can never replace a later one
  let line = Promise.resolve();
  const status = h("span", { class: "muted", role: "status" }, "Saved");
  const change = (method, path, body) => (line = line.then(async () => {
    status.textContent = "Saving";
    try {
      i = await send(method, path, body);
      showProblem("");
      status.textContent = "Saved";
    } catch (e) {
      showProblem(e.message);
      status.textContent = "Not saved";
    }
    draw();
  }));
  const save = (values) => change("PATCH", `/api/inspections/${id}`, values);

  const title = h("h1"), plan = h("dl", { class: "facts" }), result = h("aside", { class: "panel", "aria-label": "Result" }), log = h("div");
  const checked = h("input", { id: "units", inputmode: "numeric", onchange: () => {
    const n = /^\d+$/.test(checked.value.trim()) ? Number(checked.value) : null;
    if (n === null) { showProblem("Units checked must be a whole number."); checked.value = i.units_checked; } else save({ units_checked: n });
  } });
  const of = h("span"), bar = h("span"), report = h("button", { class: "primary", onclick: async () => {
    await line;
    try {
      const response = await request("GET", `/api/inspections/${id}/report.pdf`);
      download(await response.blob(), response.headers.get("content-disposition").match(/filename="(.+)"/)[1]);
      showProblem("");
    } catch (e) { showProblem(e.message); }
  } }, "Create PDF report");
  const reportNote = h("span", { class: "muted", id: "report-note" });
  const notes = h("textarea", { maxlength: 20000, value: i.notes, onchange: () => save({ notes: notes.value }) });

  function stepper(d) {
    const by = (n) => () => change("PATCH", `/api/defects/${d.id}`, { by: n });
    const count = h("input", { value: d.count, inputmode: "numeric", "aria-label": `Count of ${d.name}`, "data-key": `count${d.id}`, onchange: () => {
      if (/^\d+$/.test(count.value.trim())) change("PATCH", `/api/defects/${d.id}`, { to: Number(count.value) }); else count.value = d.count;
    } });
    return h("div", { class: "stepper" },
      h("button", { onclick: by(-1), disabled: d.count === 0, "aria-label": `Remove one: ${d.name}`, "data-key": `less${d.id}` }, "\u2212"), count,
      h("button", { onclick: by(1), "aria-label": `Add one: ${d.name}`, "data-key": `more${d.id}` }, "+"));
  }
  function draw() {
    const focused = document.activeElement?.dataset?.key;
    title.textContent = [i.reference, i.product].filter(Boolean).join(", ");
    document.title = `${title.textContent} - QC Inspection Assistant`;
    const aql = (level) => i.levels.find((l) => l.level === level).aql;
    plan.replaceChildren(...[["Lot size", units(i.lot_size)], ["Inspection level", i.level], ["AQL, major", aql("major")], ["AQL, minor", aql("minor")], ["Inspector", i.inspector], ["Date", day(i.day)]]
      .filter(([, value]) => value).map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value))));
    if (document.activeElement !== checked) checked.value = i.units_checked;
    of.textContent = `of ${number(i.sample_size)}`;
    bar.style.width = `${(i.units_checked / i.sample_size) * 100}%`;
    result.replaceChildren(...resultPanel(i.result, { PASS: "Pass", FAIL: "Fail", "NOT FINAL": "Not final" }[i.result], why(i), i.levels, i.source, i.warnings));
    report.disabled = i.result === "NOT FINAL";
    reportNote.textContent = report.disabled ? "The report is ready when the result is final." : "";
    log.replaceChildren(i.defects.length ? h("table", { class: "stack defects" },
      h("thead", {}, h("tr", {}, ["Defect", "Rule", "Level"].map((n) => h("th", { scope: "col" }, n)), h("th", { scope: "col", class: "num" }, "Count"))),
      h("tbody", {}, i.defects.map((d) => h("tr", {}, h("td", { style: { fontWeight: 500 } }, d.name),
        h("td", {}, d.rule_source && h("a", { href: `#/documents/${encodeURIComponent(d.rule_source)}/${d.rule_page}/${encodeURIComponent(d.rule_text)}` }, `Rule ${d.rule_number}`)),
        h("td", {}, capital(d.level), d.count === 0 && h("button", { class: "link", style: { marginLeft: "10px" }, "aria-label": `Delete ${d.name}`, onclick: () => change("DELETE", `/api/defects/${d.id}`, {}) }, "Delete")),
        h("td", {}, stepper(d)))))) : h("div", { class: "empty" }, h("p", {}, "Nothing logged yet. Add a defect when you find the first one.")));
    if (focused) document.querySelector(`[data-key="${focused}"]`)?.focus();
  }

  main.replaceChildren(
    h("header", { class: "head bar" }, h("div", {}, h("a", { href: "#/inspections", style: { fontSize: "14px" } }, "All inspections"), title),
      h("div", { class: "row" }, status, reportNote, report)),
    h("div", { class: "work" }, h("div", { class: "log" },
      h("section", { class: "panel" }, h("header", {}, h("h2", {}, "Sampling plan"), h("button", { class: "link", onclick: () => editDialog(null, i, {}, (n) => { i = n; draw(); }) }, "Change")),
        h("div", { class: "inside" }, plan),
        h("div", { class: "inside checked" }, h("label", { for: "units", class: "strong" }, "Units checked"), h("span", { class: "row" }, checked, of),
          h("span", { class: "progress", "aria-hidden": "true" }, bar))),
      h("section", { class: "panel" }, h("header", {}, h("h2", {}, "Defects found"), h("button", { onclick: () => defectDialog({ id, saved: (n) => { i = n; draw(); } }) }, "Add defect")), log),
      h("section", { class: "panel" }, h("div", { class: "inside" }, field("Notes for the report (optional)", notes))),
      h("div", {}, h("button", { class: "link", onclick: () => dialog("Delete this inspection?", h("p", {}, `${title.textContent} and every defect logged in it will be deleted. This can't be undone.`), "Delete inspection", async () => {
        await line;
        await send("DELETE", `/api/inspections/${id}`, {});
        location.hash = "#/inspections";
      }, "danger") }, "Delete this inspection"))), result));
  draw();
}

// Log a defect: pick the rule it breaks, or type it. With a rule from the Ask page, choose the inspection too.
export async function defectDialog({ id = null, rule = null, saved = null }) {
  let rules, open = [];
  try {
    [rules, open] = await Promise.all([get("/api/rules"), id ? [] : get("/api/inspections").then((all) => all.filter((i) => i.left > 0))]);
  } catch (e) { showProblem(e.message); return; }
  if (!id && !open.length) { showProblem("There is no inspection in progress. Start one first, then log the defect."); return; }
  let chosen = null;
  const inspection = !id && select(open.map((i) => ({ value: i.id, text: [i.reference, i.product].filter(Boolean).join(", ") })), open[0].id);
  const name = h("input", { maxlength: 300, autocomplete: "off" }), count = h("input", { value: 1, inputmode: "numeric" });
  const search = h("input", { type: "search", oninput: draw, placeholder: "" }), list = h("div", { class: "rules" }), picked = h("div");
  const levels = ["critical", "major", "minor"].map((l) => h("input", { type: "radio", name: "level", value: l }));

  function pick(r) {
    chosen = r;
    if (r && !name.value.trim()) name.value = r.name;
    // Only when the rule leaves no choice. A rule with two levels needs the inspector's eyes.
    levels.forEach((l) => { l.checked = r?.levels.length === 1 && r.levels[0] === l.value; });
    finder.hidden = Boolean(r);
    picked.replaceChildren(...(r ? [h("p", { class: "quote" }, r.text), h("div", { class: "row" }, h("span", { class: "muted" }, `${r.source}, page ${r.page}`), h("button", { type: "button", class: "link", onclick: () => { if (name.value === r.name) name.value = ""; pick(null); } }, "Choose another rule"))] : []));
  }
  function draw() {
    const wanted = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const shown = rules.filter((r) => wanted.every((w) => r.text.toLowerCase().includes(w)));
    list.replaceChildren(...(shown.length ? shown.map((r) => h("button", { type: "button", onclick: () => pick(r) }, h("b", {}, `${r.number} ${r.name}`), h("span", {}, `${capital(r.levels.join(" or "))}. ${r.source}`)))
      : [h("p", { class: "inside" }, "No rule has these words. You can still log the defect without a rule.")]));
  }
  const finder = h("div", { class: "field" }, field("Find the rule, for example \"seam\" (optional)", search), list);
  dialog("Add defect", [
    inspection && field("Inspection", inspection), finder, picked, field("What is wrong", name),
    h("fieldset", {}, h("legend", {}, "Level"), h("div", { class: "choice" }, levels.map((l) => h("label", {}, l, h("span", {}, capital(l.value)))))),
    h("div", { style: { width: "120px" } }, field("How many", count)),
  ], "Add defect", async () => {
    if (!name.value.trim()) throw new Error("Write what is wrong, or choose a rule.");
    const level = levels.find((l) => l.checked)?.value;
    if (!level) throw new Error("Choose a level: critical, major or minor.");
    if (!/^[1-9]\d*$/.test(count.value.trim())) throw new Error("How many must be 1 or more.");
    const target = id || inspection.value;
    const result = await send("POST", `/api/inspections/${target}/defects`, { name: name.value, level, count: Number(count.value),
      rule: chosen && { number: chosen.number, source: chosen.source, page: chosen.page, text: chosen.text } });
    if (saved) saved(result); else location.hash = `#/inspections/${target}`;
  });
  draw();
  if (rule) pick(rules.find((r) => r.text === rule.text && r.source === rule.source) || null);
}
