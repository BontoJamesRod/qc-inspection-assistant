"""How the pages look: the style sheet and the inspection record (verdict, limits and gauges).

Colours have jobs. Blue is for things you can press. Green and red only ever mean pass and fail,
and each also has a word next to it, because some people can't tell the two apart.
"""
from html import escape

NAMES = {"critical": "Critical", "major": "Major", "minor": "Minor"}
LIMIT = 68             # percent: where the limit line stands on every gauge, so the lines are under each other

CSS = """
:root {
  --ink: #17212b; --muted: #4f5d6b; --line: #c8d0d8; --panel: #eef1f4; --blue: #1d3f8f;
  --pass: #17653a; --fail: #ae1f1b; --pass-soft: #dcebe1; --fail-soft: #f3d9d6;
  --din: Bahnschrift, "DIN Alternate", "Roboto Condensed", "Arial Narrow", sans-serif;
}

/* page */
[data-testid="stMainBlockContainer"] { max-width: 54rem; padding-top: 2.5rem; }
[data-testid="stBottomBlockContainer"] { max-width: 54rem; }
[data-testid="stHeader"] { background: none; height: 0; min-height: 0; }
h1 { letter-spacing: -.01em; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color: var(--muted) !important; opacity: 1; }

/* the two pages, as tabs */
.st-key-page, .st-key-page [data-testid="stRadio"] { width: 100%; }
.st-key-page { border-bottom: 1px solid var(--line); }
.st-key-page [role="radiogroup"] { gap: 1.75rem; }
.st-key-page [role="radiogroup"] label { padding: .6rem 0; margin: 0 0 -1px; border-bottom: 3px solid transparent; min-height: 44px; }
.st-key-page [role="radiogroup"] label > div > div:not([data-testid]) { display: none; }          /* the round dots */
.st-key-page [role="radiogroup"] label p { font-family: var(--din); font-size: 1.1rem; color: var(--muted); }
.st-key-page [role="radiogroup"] label:has(input:checked) { border-bottom-color: var(--blue); }
.st-key-page [role="radiogroup"] label:has(input:checked) p { color: var(--ink); }
.st-key-page [role="radiogroup"] label:has(input:focus-visible) { outline: 3px solid var(--blue); outline-offset: 2px; }

/* fields are white: grey is for text from documents and for sources */
[data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stTextAreaRootElement"],
[data-testid="stDateInputField"], [data-testid="stSelectbox"] [role="group"], [data-testid="stChatInput"] > div { background: #fff; }
[data-testid="stTextInputRootElement"] *, [data-testid="stNumberInputContainer"] *, [data-testid="stTextAreaRootElement"] * { background-color: transparent; }
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button, [data-testid="stPopoverButton"] { min-height: 44px; }

/* documents */
[class*="st-key-doc_"] { border-top: 1px solid var(--line); padding: .5rem 0; }
[data-testid="stFileUploaderDropzoneInstructions"] { display: none; }

/* the chat: the question as a heading, the answer under it */
[data-testid="stChatMessage"] { background: none; padding: 0; gap: 0; }
[data-testid="stChatMessageAvatarUser"], [data-testid="stChatMessageAvatarAssistant"] { display: none; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { border-top: 1px solid var(--line); padding-top: 1.4rem; margin-top: 1rem; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p { font-family: var(--din); font-size: 1.25rem; line-height: 1.35; }

/* the inspection record */
.record { border: 1px solid var(--line); color: var(--ink); font-size: 1rem; }
.record .top { display: flex; align-items: stretch; border-bottom: 1px solid var(--line); }
.record .word { white-space: nowrap; display: flex; align-items: center; padding: .7rem 1.4rem; font: 600 2.1rem/1 var(--din); color: #fff; background: var(--ink); }
.record.pass .word { background: var(--pass); }
.record.fail .word { background: var(--fail); }
.record .why { padding: .8rem 1.1rem; align-self: center; }
.record .why strong { display: block; font: 600 1.15rem/1.3 var(--din); }
.record .why span { color: var(--muted); }
.record .wide { overflow-x: auto; }
.record table { width: 100%; border-collapse: collapse; margin: 0; }
.record th, .record td { padding: .55rem .8rem; border: 0; text-align: right; white-space: nowrap; }
.record thead th { font-weight: 400; font-size: .9rem; color: var(--muted); border-bottom: 1px solid var(--line); vertical-align: bottom; }
.record tbody tr + tr > * { border-top: 1px solid #e3e8ec; }
.record td { font: 400 1.1rem/1.3 var(--din); font-variant-numeric: tabular-nums; }
.record th:first-child { text-align: left; padding-left: 1.1rem; }
.record tbody th { font-weight: 600; color: var(--ink); }
.record td.found { font-weight: 700; }
.record th.state { text-align: left; }
.record td.state { text-align: left; font: 600 1rem/1.3 "Source Sans", sans-serif; }
.record tr.ok td.state { color: var(--pass); }
.record tr.bad td.state { color: var(--fail); }
.record td.scale, .record th.scale { width: 34%; min-width: 9rem; text-align: left; }
.record.plan table { max-width: 32rem; }
.record .foot { padding: .7rem 1.1rem; border-top: 1px solid var(--line); background: var(--panel); font-size: .95rem; }
.record .care { padding: .7rem 1.1rem; background: #fff1cc; border-bottom: 1px solid var(--line); }
.record .care p { margin: 0; }
.record .care p + p { margin-top: .4rem; }

/* text from the documents */
.brand { font: 600 1.1rem/1 var(--din); color: var(--blue); }
.rule { margin: 0; padding: .9rem 1.1rem; background: var(--panel); }
.rule strong { font: 600 1.05rem/1.3 var(--din); }
.rule blockquote { margin: .3rem 0 0; padding: 0; border: 0; color: var(--ink); white-space: pre-line; }
.rule figcaption { margin-top: .4rem; font-size: .9rem; color: var(--muted); }
ul.sources { list-style: none; margin: 0 !important; padding: 0 !important; }
.sources li { margin: 0 !important; padding: .6rem 0; }
.sources li + li { border-top: 1px solid var(--line); }
.sources p { margin: .2rem 0 0; color: var(--muted); font-size: .95rem; }
.understood { margin: 0; color: var(--ink); }

/* go / no-go gauge: the dark line is the limit, the right part is hatched so it doesn't need its colour */
.gauge { position: relative; height: 1.05rem; background: var(--pass-soft); }
.gauge i { position: absolute; top: 0; bottom: 0; right: 0;
  background: repeating-linear-gradient(135deg, var(--fail-soft) 0 5px, #e6b9b5 5px 7px); }
.gauge b { position: absolute; top: -.2rem; bottom: -.2rem; width: 2px; background: var(--ink); }
.gauge u { position: absolute; top: 50%; width: .85rem; height: .85rem; margin: -.425rem 0 0 -.425rem; border-radius: 50%;
  background: var(--pass); box-shadow: 0 0 0 2px #fff; }
.bad .gauge u { background: var(--fail); border-radius: 0; transform: rotate(45deg); }

[data-testid="stFeedback"] button { min-width: 44px; min-height: 44px; }

/* small screens: one block per defect level, so the result is never outside the screen */
@media (max-width: 46rem) {
  .record .word { font-size: 1.6rem; padding: .7rem .9rem; }
  .record thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .record table, .record tbody { display: block; }
  .record tbody tr { display: flex; flex-wrap: wrap; gap: .3rem 1.4rem; padding: .7rem 1.1rem; }
  .record tbody tr + tr { border-top: 1px solid var(--line); }
  .record tbody tr + tr > * { border: 0; }
  .record tbody th, .record tbody td { display: block; padding: 0; text-align: left; order: 2; }
  .record tbody th:first-child { flex: 1 0 35%; padding: 0; order: 0; }
  .record tbody td.state { order: 1; flex: 1 0 40%; text-align: right; }
  .record tbody td.scale { flex: 1 0 100%; width: auto; order: 3; margin-top: .3rem; }
  .record tbody td[data-label]::before { content: attr(data-label); display: block; font: 400 .85rem/1.3 "Source Sans", sans-serif; color: var(--muted); }
}
"""


def gauge(found: int, accept: int) -> str:
    """Where the count stands between 0 and the limit. The mark is never on the limit line itself."""
    if found <= accept:
        x = LIMIT * found / accept if accept else 0
        place = f"clamp(9px, {x:.1f}%, calc({LIMIT}% - 12px))"
    else:
        x = LIMIT + LIMIT * (found - accept) / (accept + 1)
        place = f"clamp(calc({LIMIT}% + 13px), {x:.1f}%, calc(100% - 10px))"
    return (f'<div class="gauge" aria-hidden="true"><i style="left:{LIMIT}%"></i><b style="left:{LIMIT}%"></b>'
            f'<u style="left:{place}"></u></div>')


def units(n: int) -> str:
    return f"{n:,} unit{'' if n == 1 else 's'}"


def sentence(record: dict) -> tuple[str, str]:
    """(the big word, the reason next to it)"""
    if record["result"] is None:
        sizes = {row["sample"] for row in record["levels"]}
        if len(sizes) > 1:
            return " / ".join(f"{n:,}" for n in sorted(sizes, reverse=True)), "units to check, different for each defect level"
        size = sizes.pop()
        return f"{size:,}", "Check every unit" if size >= record["lot_size"] else "units to check"
    bad = [row["level"] for row in record["levels"] if not row["ok"]]
    assumed = [row["level"] for row in record["levels"] if not row.get("given", True)]
    if not bad and assumed:
        return "NOT FINAL", f"It passes only if you found no {' and no '.join(assumed)} defects"      # a hurried reader sees one word
    if not bad:
        return "PASS", "All defect counts are within the limits"
    return "FAIL", f"Too many {' and '.join(bad) if len(bad) < 3 else 'critical, major and minor'} defects"


def record_html(record: dict) -> str:
    """The result of a calculation: verdict first, then every limit, then what to know about it."""
    judged = record["result"] is not None
    several = len({row["sample"] for row in record["levels"]}) > 1
    word, why = sentence(record)
    size = record["levels"][0]["sample"]
    facts = f"Lot of {units(record['lot_size'])}"
    if judged and not several:
        facts += f", sample of {units(size)}"
    facts += f", inspection level {record['level']}"

    head = ["<th scope='col'>Defects</th>"]
    head += ["<th scope='col'>Found</th>"] if judged else []
    head += ["<th scope='col'>Accept up to</th>", "<th scope='col'>Reject from</th>"]
    head += ["<th scope='col'>AQL</th>"]
    head += ["<th scope='col'>Sample</th>"] if several else []
    head += ["<th scope='col' class='scale'>Found against the limit</th>", "<th scope='col' class='state'>Result</th>"] if judged else []
    rows = []
    for row in record["levels"]:
        cells = [f"<th scope='row'>{NAMES[row['level']]}</th>"]
        if judged:
            cells.append(f"<td class='found' data-label='Found'>{row['found']:,}</td>")
        cells += [f"<td data-label='Accept up to'>{row['accept']:,}</td>", f"<td data-label='Reject from'>{row['reject']:,}</td>", f"<td data-label='AQL'>{escape(str(row['aql']))}</td>"]
        cells += [f"<td data-label='Sample'>{'all ' if row['sample'] >= record['lot_size'] else ''}{row['sample']:,}</td>"] if several else []
        if judged:
            cells += [f"<td class='scale'>{gauge(row['found'], row['accept'])}</td>",
                      f"<td class='state'>{'Within limit' if row['ok'] else 'Over limit'}</td>"]
        if judged and not row.get("given", True):
            cells[1] = "<td class='found' data-label='Found'>?</td>"
            cells[-2:] = ["<td class='scale'></td>", "<td class='state'>Not given</td>"]
        rows.append(f"<tr class='{'' if not judged or not row.get('given', True) else 'ok' if row['ok'] else 'bad'}'>{''.join(cells)}</tr>")
    warnings = "".join(f"<p>{escape(w)}</p>" for w in record["warnings"])
    kind = {"PASS": "pass", "FAIL": "fail", "NOT FINAL": "open"}.get(word, "plan")
    return (f"<section class='record {kind}' aria-label='{escape(word)}: {escape(why)}'>"
            f"<div class='top'><div class='word'>{word}</div><div class='why'><strong>{why}</strong><span>{facts}</span></div></div>"
            + (f"<div class='care'>{warnings}</div>" if warnings else "") +
            f"<div class='wide'><table><thead><tr>{''.join(head)}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            f"<div class='foot'>Limits from {escape(record['source'])}</div></section>")


def rule_html(rule: dict) -> str:
    """The exact text of a rule. HTML, not Markdown: a PDF must not add pictures or links to the page."""
    return (f"<figure class='rule'><strong>Rule from your document</strong><blockquote>{escape(rule['text'])}</blockquote>"
            f"<figcaption>{escape(rule['source'])}, page {rule['page']}</figcaption></figure>")


def files_html(names: list[str]) -> str:
    return f"<ul class='sources'>{''.join(f'<li>{escape(n)}</li>' for n in names)}</ul>"


def sources_html(sources: list[dict]) -> str:
    items = "".join(f"<li><strong>{escape(s['source'])}, page {s['page']}</strong>"
                    + (" (read from a scan)" if s["scanned"] else "")
                    + f"<p>{escape(' '.join(s['text'].split()))}</p></li>" for s in sources)
    return f"<ul class='sources'>{items}</ul>"
