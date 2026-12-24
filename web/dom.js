// Small helpers. Text always goes in as text, never as HTML, so a PDF or a file name can't add anything to the page.

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "style") Object.assign(el.style, value);
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (["value", "checked", "disabled", "hidden"].includes(key)) el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const number = (n) => Number(n).toLocaleString("en-US");
export const units = (n) => `${number(n)} unit${n === 1 ? "" : "s"}`;
export const capital = (s) => s[0].toUpperCase() + s.slice(1);
export const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export function field(label, control) {
  control.id ||= `f${Math.random().toString(36).slice(2)}`;
  return h("div", { class: "field" }, h("label", { for: control.id }, label), control);
}

export function select(options, value, props = {}) {
  const el = h("select", props, options.map((o) => h("option", { value: o.value ?? o }, o.text ?? o)));
  el.value = value;
  return el;
}

// The answers use **bold**, lists and paragraphs. Everything else is shown as it was written.
export function formatted(text) {
  const bold = (line) => line.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? h("strong", {}, part) : part));
  const out = h("div", { class: "text" });
  let list = null;
  for (const line of text.split("\n").map((l) => l.trim())) {
    const item = line.match(/^(?:([-*])|\d+[.)])\s+(.*)/);
    if (!line) { list = null; continue; }
    if (!item) { list = null; out.append(h("p", {}, bold(line))); continue; }
    const kind = item[1] ? "UL" : "OL";
    if (list?.tagName !== kind) { list = h(kind); out.append(list); }
    list.append(h("li", {}, bold(item[2])));
  }
  return out;
}

const problem = document.getElementById("problem");
export function showProblem(text) {
  problem.textContent = text;
  problem.hidden = !text;
}

export async function request(method, path, body, raw = false) {
  let response;
  try {
    response = await fetch(path, {
      method, headers: { "X-QC-App": "1" }, body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error("The app has stopped. Start it again, then reload this page.");
  }
  if (response.ok) return response;
  const known = await response.json().catch(() => null);
  throw new Error(known?.error || "Something went wrong in the app. Try again.");
}
export const get = async (path) => (await request("GET", path)).json();
export const send = async (method, path, body) => (await request(method, path, body)).json();

// A dialog with one main button. submit() may throw: its message is shown in the dialog, which stays open.
export function dialog(title, content, button, submit, kind = "primary") {
  const error = h("p", { class: "error", role: "alert", hidden: true });
  const ok = h("button", { class: kind, type: "submit" }, button);
  const close = () => el.close();
  const form = h("form", {
    novalidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      if (ok.disabled) return;
      ok.disabled = true;
      error.hidden = true;
      try {
        await submit();
        close();
      } catch (problem) {
        error.textContent = problem.message;
        error.hidden = false;
        error.scrollIntoView({ block: "nearest" });
      } finally { ok.disabled = false; }
    },
  }, h("header", {}, h("h2", {}, title)), h("div", { class: "inside" }, content, error),
  h("footer", {}, h("button", { type: "button", onclick: close }, "Cancel"), ok));
  const el = h("dialog", { "aria-label": title, onclose: () => el.remove() }, form);
  document.body.append(el);
  el.showModal();
  return el;
}

export function download(blob, name) {
  const url = URL.createObjectURL(blob);
  h("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
