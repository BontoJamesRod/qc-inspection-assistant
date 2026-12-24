"""Read pages with tables or columns in the right order.

A PDF only stores where each piece of text goes, in the order the program happened to save it.
So a table loses its headers, and two columns can come out mixed line by line.

    words and drawn lines, with their places
      -> tables with drawn lines, then columns and tables made with empty space only
      -> every table row as "Flaw: Oil stain; Zone A: Not allowed; Zone C: 6 mm", columns one after the other

A page with neither gives None, and the normal reader (loader.py) is used.
"""
import ctypes
import math
import re
from dataclasses import dataclass, field, replace
from statistics import median

import pypdfium2 as pdfium
import pypdfium2.raw as raw

NEAR = 3.0              # points; drawn lines closer than this are the same line
BREAK = 4.5             # Word leaves small breaks in a line where cells meet
MARGIN = 8.0            # Word colours a cell without its margins, so lines this close with nothing between are one line
MAX_LINES = 3000        # more than this is a drawing, not a table
MARKER = re.compile(r"[•▪●○◦‣·*\-–\uf0b7\uf0a7\uf0d8\uf0fc]|\(?[0-9a-zA-Z]{1,2}[.)]|\d{1,2}\.\d{1,2}\.?")     # a bullet or a rule number
TICK = re.compile(r"[✓✔✗✘☑☒☐√xXyYnN]")


@dataclass
class Item:
    """A word, or a whole table that was already read."""
    x0: float
    x1: float
    top: float
    bottom: float
    text: str
    base: float = 0.0
    bold: bool = False
    table: "Table | None" = None
    turned: bool = False    # printed sideways, such as a narrow column header
    parts: "list[Item] | None" = None        # the words a marker was put together with


@dataclass
class Table:
    rows: list[list[str]]
    bold: list[list[bool]]
    xs: list[tuple] = field(default_factory=list)            # (left, right) of every column
    header: list[str] | None = None
    joined: list[list[bool]] = field(default_factory=list)   # True: one cell together with the cell on its left
    ruled: bool = False
    place: tuple = (0.0, 1.0)                                # top and bottom, as a part of the page height

    def __post_init__(self):
        self.joined = self.joined or [[False] * len(r) for r in self.rows]
        self.sides = (self.xs[0][0], self.xs[-1][1]) if self.xs else (0.0, 0.0)      # tidy() can remove a column


# ---------- what is on the page ----------

def is_bold(text_page, i: int) -> bool:
    name, flags = ctypes.create_string_buffer(100), ctypes.c_int()
    raw.FPDFText_GetFontInfo(text_page, i, name, 100, flags)
    return raw.FPDFText_GetFontWeight(text_page, i) >= 600 or bool(re.search(rb"bold|black|heavy", name.value, re.I))


def page_words(page) -> tuple[list[Item], list[str]]:
    """(words, slanted text). Slanted text is a watermark: it lies across the page and belongs to no line."""
    text_page = page.get_textpage()
    height = page.get_height()
    items, slanted, chars, turned = [], [], [], []

    def flush():
        if chars:
            text = "".join(c[0] for c in chars)
            items.append(Item(chars[0][1], max(c[2] for c in chars), min(c[3] for c in chars), max(c[4] for c in chars),
                              text, chars[0][5], chars[0][6]))
            chars.clear()

    def flush_turned():
        text = "".join(c[0] for c in turned).strip()
        if text and turned[0][5]:
            x0, x1, top, bottom = (f(c[k] for c in turned) for f, k in ((min, 1), (max, 2), (min, 3), (max, 4)))
            items.append(Item(x0, x1, top, bottom, " ".join(text.split()), bottom, turned[0][6], turned=True))
        elif text:
            slanted.append(text)
        turned.clear()

    x, y = ctypes.c_double(), ctypes.c_double()
    for i in range(text_page.count_chars()):
        code = raw.FPDFText_GetUnicode(text_page, i)
        char = "-" if code == 2 else chr(code) if code < 0x110000 else ""       # 2 = a hyphen at the end of a line
        if code in (10, 13):
            continue             # pdfium also puts these inside a number ("1", new line, "1"); the places decide below
        if not char.strip() or code < 32 and code != 2:
            flush()
            if turned:
                turned.append((" ", *turned[-1][1:]))
            continue
        left, bottom, right, top = text_page.get_charbox(i, loose=True)
        raw.FPDFText_GetCharOrigin(text_page, i, x, y)
        size = max(1.0, top - bottom)
        base = height - y.value
        angle = raw.FPDFText_GetCharAngle(text_page, i) % math.pi
        if 0.1 < angle < math.pi - 0.1:
            flush()
            box = (left, right, height - top, height - bottom)
            step = 2 * max(right - left, top - bottom)
            next_line = turned and turned[-1][5] and abs(left - turned[-1][1]) > 0.3 * (right - left)
            if turned and (next_line or abs(left - turned[-1][1]) > step or abs(box[2] - turned[-1][3]) > step or turned[-1][7] != round(angle, 1)):
                flush_turned()
            turned.append((char, *box, abs(angle - math.pi / 2) < 0.1, is_bold(text_page, i), round(angle, 1)))
            continue
        flush_turned()
        if chars and (abs(base - chars[-1][5]) > 0.3 * size or left - chars[-1][2] > (0.1 if char.isdigit() and chars[-1][0].isdigit() else 0.25) * size or left < chars[-1][1] - 1):
            flush()
        if chars:
            bold = chars[0][6]
        else:
            bold = is_bold(text_page, i)
        chars.append((char, left, right, height - top, height - bottom, base, bold))
    flush()
    flush_turned()
    text_page.close()
    return items, slanted


def merge(edges: list[tuple]) -> list[tuple]:
    """[(place, start, end)] with pieces of the same line put together."""
    rows = []
    for place, a, b in sorted(edges):
        if not rows or place - rows[-1][0] > NEAR / 2:
            rows.append((place, []))
        rows[-1][1].append((a, b))
    out = []
    for place, pieces in rows:
        start, end = None, None
        for a, b in sorted(pieces):
            if end is not None and a <= end + BREAK:
                end = max(end, b)
                continue
            if end is not None:
                out.append((place, start, end))
            start, end = a, b
        out.append((place, start, end))
    return out


def drawn_lines(page) -> tuple[list[tuple], list[tuple]]:
    """(horizontal, vertical) edges of every line and box on the page. Coloured cells count too."""
    height, across, down = page.get_height(), [], []
    x, y = ctypes.c_float(), ctypes.c_float()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        matrix, start, last = obj.get_matrix(), None, None
        for n in range(raw.FPDFPath_CountSegments(obj)):
            segment = raw.FPDFPath_GetPathSegment(obj, n)
            raw.FPDFPathSegment_GetPoint(segment, x, y)
            px, py = matrix.on_point(x.value, y.value)
            point, kind = (px, height - py), raw.FPDFPathSegment_GetType(segment)
            pairs = [(last, point)] if kind == raw.FPDF_SEGMENT_LINETO and last else []
            if kind == raw.FPDF_SEGMENT_MOVETO:
                start = point
            last = point
            if raw.FPDFPathSegment_GetClose(segment) and start:
                pairs.append((point, start))
            for (ax, ay), (bx, by) in pairs:
                if abs(ay - by) < 0.5 and abs(ax - bx) > 4:
                    across.append((ay, min(ax, bx), max(ax, bx)))
                elif abs(ax - bx) < 0.5 and abs(ay - by) > 4:
                    down.append((ax, min(ay, by), max(ay, by)))
        if len(across) + len(down) > 4 * MAX_LINES:
            return [], []
    across, down = merge(across), merge(down)
    return (across, down) if len(across) + len(down) <= MAX_LINES else ([], [])


# ---------- tables with drawn lines ----------

def places(values: list[float], middles: list[float]) -> list[tuple]:
    """[(first, last)] places of the lines. middles = where the words are: lines with a word between them stay apart."""
    out = []
    for v in sorted(values):
        if out and (v - out[-1][1] <= NEAR or v - out[-1][1] <= MARGIN and not any(out[-1][1] < m < v for m in middles)):
            out[-1] = (out[-1][0], v)
        else:
            out.append((v, v))
    return out


def grids(across: list[tuple], down: list[tuple]) -> list[tuple]:
    """Lines that touch each other belong to one table."""
    groups = []
    for v in down:
        x, a, b = v
        touching = [h for h in across if a - BREAK <= h[0] <= b + BREAK and h[1] - BREAK <= x <= h[2] + BREAK]
        joined = ({v}, set(touching))
        rest = []
        for g in groups:
            if g[1] & joined[1]:
                joined = (joined[0] | g[0], joined[1] | g[1])
            else:
                rest.append(g)
        groups = rest + [joined]
    return [(list(h), list(v)) for v, h in groups if len(h) >= 3 and len(v) >= 3]


def lines_of(words: list[Item]) -> list[list[Item]]:
    """Words on the same height form one line, left to right."""
    lines = []
    for w in sorted(words, key=lambda w: w.base):
        if lines and w.base - lines[-1][-1].base <= 0.4 * (w.bottom - w.top):
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def plain(words: list[Item]) -> str:
    """The words as one text. A table inside a cell is written as its rows."""
    return " ".join(" / ".join(table_text(finish(w.table)).split("\n")) if w.table else w.text
                    for line in lines_of(words) for w in line)


def read_grid(across: list[tuple], down: list[tuple], words: list[Item]) -> list[tuple[Table, tuple]]:
    """The tables in one grid, with their places. A report is often one grid with a form and a few tables in it."""
    near = [w for w in words if min(v[1] for v in down) <= (w.top + w.bottom) / 2 <= max(v[2] for v in down)
            and min(h[1] for h in across) <= (w.x0 + w.x1) / 2 <= max(h[2] for h in across)]
    x_lines = places([v[0] for v in down], [(w.x0 + w.x1) / 2 for w in near])
    y_lines = places([h[0] for h in across], [(w.top + w.bottom) / 2 for w in near])
    xs, ys = [(a + b) / 2 for a, b in x_lines], [(a + b) / 2 for a, b in y_lines]
    n_rows, n_cols = len(ys) - 1, len(xs) - 1
    if n_rows < 2 or n_cols < 2:
        return []
    # Cells with no line between them are one cell: "Cotton" next to both "Washing" and "Rubbing".
    owner = {(r, c): (r, c) for r in range(n_rows) for c in range(n_cols)}

    def find(cell):
        while owner[cell] != cell:
            cell = owner[cell]
        return cell

    def line_left(r, c):         # is there a line on the left side of this cell?
        my = (ys[r] + ys[r + 1]) / 2
        return any(x_lines[c][0] - NEAR <= v[0] <= x_lines[c][1] + NEAR and v[1] <= my <= v[2] for v in down)

    # Only the header has lines between the columns: the empty space shows the columns better.
    open_rows, lines_above = 0, []
    for r in range(n_rows):
        cuts = [xs[c] for c in range(1, n_cols) if line_left(r, c)]
        if not set(cuts) < set(lines_above):
            open_rows, lines_above = 0, cuts
            continue
        ws = [w for w in near if ys[r] <= (w.top + w.bottom) / 2 < ys[r + 1]]
        lines = [line for line in lines_of(ws) if any(a.x1 <= x <= b.x0 and b.x0 - a.x1 >= 0.6 * (a.bottom - a.top)
                                                      for a, b in zip(line, line[1:]) if not any(a.x1 <= c <= b.x0 for c in cuts)
                                                      for x in lines_above)]
        open_rows += len(lines)
        if open_rows >= 2:
            return []
    for r in range(n_rows):
        for c in range(n_cols):
            mx = (xs[c] + xs[c + 1]) / 2
            if c + 1 < n_cols and not line_left(r, c + 1):
                owner[find((r, c + 1))] = find((r, c))
            if r + 1 < n_rows and not any(
                    y_lines[r + 1][0] - NEAR <= h[0] <= y_lines[r + 1][1] + NEAR and h[1] <= mx <= h[2] for h in across):
                owner[find((r + 1, c))] = find((r, c))
    inside = {}
    for w in words:
        mx, my = (w.x0 + w.x1) / 2, (w.top + w.bottom) / 2
        r = next((r for r in range(n_rows) if ys[r] <= my < ys[r + 1]), None)
        c = next((c for c in range(n_cols) if xs[c] <= mx < xs[c + 1]), None)
        if r is not None and c is not None:
            inside.setdefault(find((r, c)), []).append(w)
    if len(inside) < 4:
        return []                # a box around some text, not a table
    texts = {cell: plain(ws) for cell, ws in inside.items()}
    bolds = {cell: all(w.bold for w in ws) for cell, ws in inside.items()}
    rows = [[texts.get(find((r, c)), "") for c in range(n_cols)] for r in range(n_rows)]
    bold = [[bolds.get(find((r, c)), False) for c in range(n_cols)] for r in range(n_rows)]
    joined = [[c > 0 and find((r, c)) == find((r, c - 1)) for c in range(n_cols)] for r in range(n_rows)]
    columns = list(zip(xs, xs[1:]))
    out = []
    cells = [[find((r, c)) for c in range(n_cols)] for r in range(n_rows)]
    # A frame around a page: the text in it is read as a normal page.
    frames = {r for r in range(n_rows) if len(set(cells[r])) == 1 and cells[r][0] == (r, 0) and (r + 1 == n_rows or cells[r + 1][0] != (r, 0))
              and (len(lines_of(inside.get((r, 0), []))) >= 6 or any(w.table for w in inside.get((r, 0), [])))}
    for a, b in table_ends(rows, bold, joined, cells, frames):
        if a in frames:
            continue
        out.append((Table(rows[a:b], bold[a:b], columns, joined=joined[a:b], ruled=True), (xs[0], ys[a], xs[-1], ys[b])))
    return out


def table_ends(rows: list, bold: list, joined: list, cells: list, frames: set) -> list[tuple[int, int]]:
    """[(first row, row after the last)] of each table in a grid. A new one starts where the columns change."""
    starts = [0]
    head = {c for c, j in enumerate(joined[0]) if not j and c}
    for r in range(1, len(rows)):
        cuts = {c for c, j in enumerate(joined[r]) if not j and c}
        if set(cells[r]) & set(cells[r - 1]):
            head |= cuts if r - starts[-1] == 1 else set()
            continue             # a cell goes on from the row above
        full = [c for c in range(len(rows[r])) if rows[r][c] and not joined[r][c]]
        # The same header again, or a header under a title, with other names in it.
        again = len(full) > 1 and all(bold[r][c] for c in full) and r + 1 < len(rows) and not all(
            bold[r + 1][c] for c in full if rows[r + 1][c]) and not any(re.search(r"\d", rows[r][c]) for c in full) and (
            rows[r][0] == rows[starts[-1]][0] or not any(not j for j in joined[r - 1][1:]))
        if not head or again or {r, r - 1} & frames or not (cuts <= head or cuts >= head):
            starts.append(r)
            head = cuts
    return list(zip(starts, starts[1:] + [len(rows)]))


# ---------- table -> text ----------

def tidy(t: Table) -> None:
    """Without empty rows and columns."""
    keep = [i for i, r in enumerate(t.rows) if any(r)]
    t.rows, t.bold, t.joined = ([part[i] for i in keep] for part in (t.rows, t.bold, t.joined))
    width = range(len(t.rows[0]) if t.rows else 0)
    used = [c for c in width if any(r[c] and not j[c] for r, j in zip(t.rows, t.joined))]
    t.rows, t.bold, t.joined = ([[r[c] for c in used] for r in part] for part in (t.rows, t.bold, t.joined))
    t.xs = [t.xs[c] for c in used]


def is_value(cell: str) -> bool:
    return bool(re.match(r"[\d.,±+≤≥<>\-–]", cell) or TICK.fullmatch(cell))


def is_form(t: Table) -> bool:
    """Names next to values ("Buyer | Northline | Port | Karachi"): the first row is no header."""
    if any(c.endswith(":") for r in t.rows for c in r):
        return True
    below, bold = t.rows[1:], t.bold[1:]
    labels = [all(b[c] for r, b in zip(below, bold) if r[c]) for c in range(len(below[0]))]
    if len(labels) == 2:
        return labels[0]
    if labels[0] and any(labels[1:]) and not all(labels):
        return True              # bold names in more than one column
    if len(labels) != 4 or all(t.bold[0]):
        return False
    names = [r[2] for r in below]
    return len(set(names)) == len(names) and not any(is_value(r[c]) for r in below for c in (0, 2))


def find_header(t: Table) -> None:
    """The first row is the header if it is bold and the next isn't, or if a column has only values below a name."""
    if t.header or len(t.rows) < 2 or len(t.rows[0]) < 2 or is_form(t):
        return
    first = t.rows[0]
    row_bold = lambda i: all(b for b, x in zip(t.bold[i], t.rows[i]) if x)  # noqa: E731
    is_bold_header = row_bold(0) and sum(map(bool, first)) >= 2 and not all(
        b for b, x in zip(t.bold[1][1:], t.rows[1][1:]) if x)

    def values_below(c):
        cells = [r[c] for r in t.rows[1:] if r[c]]
        return len(cells) >= 1 and not is_value(first[c]) and sum(map(is_value, cells)) > len(cells) / 2

    same_look = all(t.bold[0][1:]) == all(b for b, x in zip(t.bold[1][1:], t.rows[1][1:]) if x)
    if is_bold_header or (same_look and len(first) >= 3 and all(first[1:]) and not any(re.search(r"\d", c) for c in first[1:])
                          and any(values_below(c) for c in range(1, len(first)))):
        header, joined = t.rows.pop(0), t.joined.pop(0)
        was_bold = all(t.bold.pop(0)[1:])
        # "Limit" over "Front" and "Back" -> "Limit Front", "Limit Back"
        if any(joined) and len(t.rows) > 1:
            under = t.rows[0]
            if (was_bold and row_bold(0)) or any(a and a == b for a, b in zip(header, under)):
                t.rows, t.bold, t.joined = t.rows[1:], t.bold[1:], t.joined[1:]
                header = [a if a == b else f"{a} {b}".strip() for a, b in zip(header, under)]
        t.header = header


def follows(t: Table, last: Table | None) -> bool:
    """Every column of this table is at the place of a column in the last one."""
    if not last or not last.header or not t.rows or len(t.xs) < 2:
        return False
    if t.ruled and last.ruled and any(abs(a - b) > NEAR for a, b in zip(t.sides, last.sides)):
        return False
    names = []
    for a, b in t.xs:
        near = [c for c, (x0, x1) in enumerate(last.xs) if (
            min(abs(a - x0), abs(b - x1), abs(a + b - x0 - x1) / 2) <= 2 * NEAR if last.ruled == t.ruled
            else min(b, x1) - max(a, x0) >= 0.9 * min(b - a, x1 - x0))]        # the words lie between the lines
        if len(near) != 1 or near[0] <= (names[-1] if names else -1):
            return False
        names.append(near[0])
    if names[0] != 0 or t.ruled and last.ruled and any(
            max(abs(a - last.xs[c][0]), abs(b - last.xs[c][1])) > NEAR for (a, b), c in zip(t.xs, names)):
        return False
    t.header = [last.header[c] for c in names]
    if t.rows[0] == t.header:
        t.rows, t.bold, t.joined = t.rows[1:], t.bold[1:], t.joined[1:]
    return True


def finish(t: Table, last: Table | None = None) -> Table:
    """Header and rows ready to be written. last = the table this one may continue."""
    if t.header is None:
        tidy(t)
        first_bold = bool(t.rows) and all(t.bold[0])
        if first_bold:
            find_header(t)
        if not t.header and not follows(t, last):
            find_header(t)
    return t


def table_text(t: Table) -> str:
    out = []
    # "Buyer: Northline" only when the left side is a name; two addresses next to each other are not.
    pairs = t.rows and len(t.rows[0]) == 2 and not any(":" in r[0].rstrip(": ") for r in t.rows) and (
        t.ruled or all(b[0] for b in t.bold) or any(r[0].endswith(":") for r in t.rows) or all(is_value(r[1]) for r in t.rows))
    for row, joined in zip(t.rows, t.joined):
        cells = [c for c, j in zip(row, joined) if c and not j]
        if len(cells) == 1 and (not t.header or row[0]):
            out.append(cells[0])
        elif t.header:
            # A cell over several columns counts for each of them. A label over the first columns ("Subtotal") has no header.
            label = len(row) > 1 and joined[1]
            parts = []
            for c, (name, cell) in enumerate(zip(t.header, row)):
                wide = joined[c] or c + 1 < len(row) and joined[c + 1]
                if not cell or joined[c] and (label and wide or t.header[c - 1] == name):
                    continue
                parts.append(cell if not name or label and wide else f"{name}: {cell}")
            out.append("; ".join(parts))
        elif pairs:
            out.append(f"{cells[0].rstrip(':')}: {cells[1]}")
        else:                    # an empty cell stays visible, or a tick would lose its column
            out.append(" | ".join(c for c, j in zip(row, joined) if not j))
    return "\n".join(out)


# ---------- columns, and tables without lines ----------

def bands(items: list[Item]) -> list[list[Item]]:
    """Items whose heights overlap. Between two bands the page is empty from left to right."""
    out, bottom = [], None
    for w in sorted(items, key=lambda w: w.top):
        slack = 0 if w.table else 0.15 * (w.bottom - w.top)       # lines set close together still count as separate
        if bottom is None or w.top + slack >= bottom - slack:
            out.append([])
            bottom = w.bottom
        out[-1].append(w)
        bottom = max(bottom, w.bottom)
    return out


def gutters(items: list[Item], width: float) -> list[tuple]:
    """Empty strips from top to bottom, with text on both sides."""
    out, right = [], None
    for w in sorted(items, key=lambda w: w.x0):
        if right is not None and w.x0 - right >= width:
            out.append((right, w.x0))
        right = w.x1 if right is None else max(right, w.x1)
    return out


def closest(words: list[Item], size: float) -> float:
    """The smallest space between two columns of a table: clearly more than the space between two words."""
    letters = [(w.x1 - w.x0) / len(w.text) for w in words if len(w.text) > 1]
    typewriter = letters and max(letters) - min(letters) < 0.05 * max(letters)      # there a space is as wide as a letter
    return (0.8 if typewriter else 0.4) * size


def starts_right(pair: list[list[Item]], width: float) -> bool:
    """The right column begins a little higher than the left one."""
    if len(pair) < 2:
        return False
    gaps = gutters(pair[0] + pair[1], width)
    space = min(w.top for w in pair[1]) - max(w.bottom for w in pair[0])
    return bool(gaps) and space < width and min(w.x0 for w in pair[0]) >= gaps[0][1] - 0.01


def split(items: list[Item], gaps: list[tuple]) -> list[list[Item]]:
    cells = [[] for _ in range(len(gaps) + 1)]
    for w in items:
        cells[sum(w.x0 >= g[1] - 0.01 for g in gaps)].append(w)
    return cells


def join_markers(words: list[Item]) -> list[Item]:
    """A bullet or number belongs to the text after it, or lists would look like a table."""
    out = []
    for line in lines_of(words):
        last = None
        for w in line:
            # "-" or "2.5" with a number after it are two cells of a table.
            if last and MARKER.fullmatch(last.text) and 0 <= w.x0 - last.x1 < 40 and not is_value(w.text):
                last.parts = [replace(last), w]
                last.text, last.x1 = f"{last.text} {w.text}", w.x1
                last.top, last.bottom = min(last.top, w.top), max(last.bottom, w.bottom)
            else:
                out.append(w)
                last = w
    return out


def is_text_columns(rows: list[list[list[Item]]]) -> bool:
    """Running text next to running text, not the cells of a table."""
    columns = list(zip(*rows))
    if any(w.table for row in rows for cell in row for w in cell):
        return True
    lists = 0
    for col in columns[1:]:
        cells = [plain(cell) for cell in col if cell]
        marked = [c for c in cells if MARKER.match(c + " ") and re.match(r"\S+ [A-Z]", c)]
        # "2.5 Repair" and "- Repair" are two cells of a table, unless they are long and every new line has such a marker.
        starts = [c for i, c in enumerate(cells) if c in marked or i and re.match(r"[A-Z\d.–-]", c)]
        chapters = {m[1] for c in marked if (m := re.match(r"(\d{1,2})\.\d", c))}
        if marked and len(chapters) < 2 and (re.match(r"[^\d–-]", "".join(marked)) or (
                len(marked) >= 0.6 * len(starts) and median(len(c.split()) for c in marked) > 4)):
            lists += len(marked)
    if lists >= 2:
        return True
    if len(columns) > 3:
        return False
    for col in columns:
        lines = [line for cell in col if cell for line in lines_of(cell)]
        widths = [line[-1].x1 - line[0].x0 for line in lines]
        if median(len(line) for line in lines) < 4 or median(widths) < 0.6 * max(widths):
            return False
    return True


def in_paragraph(part: list[list[Item]], gaps: list[tuple], all_bands: list[list[Item]], size: float) -> bool:
    """Wide spaces that happen to lie under each other in justified text: the line above or below runs on through them."""
    ends = lambda band: (min(w.x0 for w in band), max(w.x1 for w in band))  # noqa: E731
    x0, x1 = ends([w for b in part for w in b])
    at = next(i for i, b in enumerate(all_bands) if b is part[0])
    for n, near in ((at - 1, part[0]), (at + len(part), part[-1])):
        if len(part) > 5 or not 0 <= n < len(all_bands) or any(w.table for w in all_bands[n]):
            continue
        space = max(min(w.top for w in b) for b in (near, all_bands[n])) - min(max(w.bottom for w in b) for b in (near, all_bands[n]))
        a, b = ends(all_bands[n])
        if space < 0.3 * size and abs(a - x0) < 2 and abs(b - x1) < 2 and len(gutters(all_bands[n], size)) < len(gaps):
            return True
    return False


def goes_on_below(words: list[Item], columns: list[list[Item]], size: float) -> bool:
    """The last paragraphs of text columns: one column may be longer, or both have only a line or two left."""
    if len(gutters([w for c in columns for w in c] + words, size)) != len(columns) - 1:
        return False
    parts = split(words, gutters([w for c in columns for w in c], size))
    if sum(map(bool, parts)) > 1:
        return True
    lines = lines_of(words)      # a single short line is more likely a heading under the columns
    column = columns[[bool(p) for p in parts].index(True)]
    width = max(w.x1 for w in column) - min(w.x0 for w in column)
    return len(lines) > 1 and max(line[-1].x1 - line[0].x0 for line in lines) > 0.6 * width


def spaced_table(rows: list[list[list[Item]]], group: list[list[Item]]) -> Table:
    """A table made with empty space. A line close under the last one continues the same row."""
    size = median(w.bottom - w.top for b in group for w in b)
    space = [min(w.top for w in b) - max(w.bottom for w in a) for a, b in zip(group, group[1:])]
    wrapped = bool(space) and max(space) - min(space) > 0.3 * size
    limit = (max(space) + min(space)) / 2 if wrapped else None
    close = [row for gap, row in zip(space, rows[1:]) if wrapped and gap < limit]
    if sum(bool(row[0]) and sum(map(bool, row)) > 1 for row in close) > len(close) / 2:
        wrapped = False          # these are full rows; only the space under the header or a group is bigger

    def goes_on(row):            # one cell, or no cell that starts like a new one
        cells = [plain(c) for c in row if c]
        return not row[0] and (len(cells) == 1 or not any(c[0].isupper() or is_value(c) for c in cells))

    merged = [[list(c) for c in rows[0]]]
    for gap, row in zip(space, rows[1:]):
        if (gap < limit) if wrapped else goes_on(row):
            for cell, more in zip(merged[-1], row):
                cell.extend(more)
        else:
            merged.append([list(c) for c in row])
    return Table([[plain(c) for c in r] for r in merged], [[bool(c) and all(w.bold for w in c) for c in r] for r in merged],
                 [(min(w.x0 for r in rows for w in r[c]), max(w.x1 for r in rows for w in r[c])) for c in range(len(rows[0]))])


def read_region(items: list[Item], found: list, height: float, depth: int = 0) -> list:
    """The parts of a region in reading order: lines of text and tables."""
    if not items:
        return []
    size = median(w.bottom - w.top for w in items)
    all_bands, out, i = bands(items), [], 0
    while i < len(all_bands):
        group = [all_bands[i]]
        if depth < 3 and (gutters(group[0], size) or starts_right(all_bands[i:i + 2], size)):
            for band in all_bands[i + 1:]:
                space = min(w.top for w in band) - max(w.bottom for w in group[-1])
                if space > 4 * size or not gutters([w for b in group for w in b] + band, size):
                    break
                group.append(band)
            # A wide empty space splits the group, so text columns and a table below them are read apart.
            spaces = [min(w.top for w in b) - max(w.bottom for w in a) for a, b in zip(group, group[1:])]
            usual = median(spaces) if spaces else 0
            parts = [[group[0]]]
            for space, band in zip(spaces, group[1:]):
                if space > max(1.2 * size, 1.8 * usual):
                    parts.append([])
                parts[-1].append(band)
            taken, columns = 0, None
            for part in parts:
                words = [w for b in part for w in b]
                gaps = gutters(words, size)
                rows = [split(b, gaps) for b in part]
                both = sum(sum(map(bool, r)) > 1 for r in rows)
                # Columns can be one tall band when their lines are not on the same height.
                tall = gaps and all(len(lines_of(c)) >= 3 for c in split(words, gaps))
                if not gaps or (both < 3 and not tall):
                    if columns and goes_on_below(words, columns, size):
                        for col, more in zip(columns, split(words, gutters([w for c in columns for w in c], size))):
                            col.extend(more)
                        taken += len(part)
                        continue
                    break
                if tall and is_text_columns(rows):
                    if columns and len(columns) == len(gaps) + 1:
                        for col, more in zip(columns, split(words, gaps)):
                            col.extend(more)
                    else:
                        out += [p for c in columns or [] for p in read_region(c, found, height, depth + 1)]
                        columns = split(words, gaps)
                    found.append("columns")
                elif both >= 3 and not in_paragraph(part, gaps, all_bands, size):
                    out += [p for c in columns or [] for p in read_region(c, found, height, depth + 1)]
                    columns = None
                    # In a table the columns can be closer together than columns of text.
                    part = [[p for w in b for p in w.parts or [w]] for b in part]
                    near = closest([w for b in part for w in b], size)
                    gaps = gutters([w for b in part for w in b], near)
                    # A wide header can close the gaps so far that its line was left out: "Defect Critical Major".
                    above = [w for w in all_bands[i - 1] if not w.table] if i and not taken else []
                    if above and out[-1:] == [" ".join(w.text for w in above)] and len(lines_of(above)) == 1 \
                            and min(w.top for b in part for w in b) - max(w.bottom for w in above) < max(
                            size, 1.5 * median(min(w.top for w in b) - max(w.bottom for w in a) for a, b in zip(part, part[1:]))):
                        head = sorted((p for w in above for p in w.parts or [w]), key=lambda w: w.x0)
                        closer = gutters([w for b in part for w in b] + head, near)
                        if len(closer) == len(gaps) and all(split(head, closer)):
                            out.pop()
                            part, gaps = [head, *part], closer
                    out.append(spaced_table([split(b, gaps) for b in part], part))
                    out[-1].place = (min(w.top for b in part for w in b) / height, max(w.bottom for b in part for w in b) / height)
                    found.append("table")
                else:
                    break
                taken += len(part)
            out += [p for c in columns or [] for p in read_region(c, found, height, depth + 1)]
            if taken:
                i += taken
                continue
        all_bands[i].sort(key=lambda w: w.x0)
        for line in lines_of([w for w in all_bands[i] if not w.table]):
            out.append(" ".join(w.text for w in line))
        out += [w.table for w in all_bands[i] if w.table]
        i += 1
    return out


# ---------- the whole document ----------

def read_page(page) -> list | None:
    if page.get_rotation():
        return None
    (words, slanted), found = page_words(page), []
    if not words:
        return None
    # The smallest first: a table inside a cell must be read before the table around it.
    area = lambda g: (max(h[2] for h in g[0]) - min(h[1] for h in g[0])) * (max(v[2] for v in g[1]) - min(v[1] for v in g[1]))  # noqa: E731
    for across, down in sorted(grids(*drawn_lines(page)), key=area):
        for table, (x0, y0, x1, y1) in read_grid(across, down, words):
            words = [w for w in words if not (x0 <= (w.x0 + w.x1) / 2 <= x1 and y0 <= (w.top + w.bottom) / 2 <= y1)]
            table.place = (y0 / page.get_height(), y1 / page.get_height())
            words.append(Item(x0, x1, y0, y1, "", y1, table=table))
            found.append("table")
    slanted += [w.text for w in words if w.turned]           # sideways text outside a table: a note in the margin
    words = [w for w in words if not w.turned]
    texts = join_markers([w for w in words if not w.table])
    parts = read_region(texts + [w for w in words if w.table], found, page.get_height())
    return parts + slanted if found else None


def lost_numbers(page, text: str) -> bool:
    """Is a number that stands on the page missing from the result?"""
    words = page_words(page)
    on_page = " ".join([w.text for w in words[0]] + words[1])
    return bool(set(re.findall(r"\d+", on_page)) - set(re.findall(r"\d+", text)))


def page_result(page, parts: list, last: Table | None) -> tuple[str, Table | None]:
    """(text, the table that may go on on the next page)"""
    for i, t in enumerate(parts):
        if isinstance(t, Table):
            # A table keeps its header on the next page (under a page header of a few lines),
            # and when only some of its rows are coloured and so were read apart.
            before = parts[i - 1] if i else None
            if isinstance(before, Table):
                finish(t, before if before.ruled != t.ruled else None)
            else:
                first = not any(isinstance(p, Table) for p in parts[:i])
                finish(t, last if t.place[0] < 0.35 and i <= 3 and first else None)
    tables = [p for p in parts[-4:] if isinstance(p, Table)]
    last = tables[-1] if tables and tables[-1].place[1] > 0.7 else None
    return "\n".join(filter(None, (table_text(p) if isinstance(p, Table) else p for p in parts))), last


def read_layouts(pdf_path, skip: set[int] = frozenset()) -> dict[int, str]:
    """{page number: text} for the pages with tables or columns. skip = pages that are scans."""
    result, last = {}, None
    try:
        pdf = pdfium.PdfDocument(pdf_path)
    except pdfium.PdfiumError as e:
        raise ValueError(f"{pdf_path} can't be opened") from e
    try:
        for n in range(1, len(pdf) + 1):
            if n in skip:
                last = None
                continue
            page = pdf[n - 1]
            try:
                parts = read_page(page)
                text, last = page_result(page, parts, last) if parts else ("", None)
                if text and not lost_numbers(page, text):
                    result[n] = text
            except Exception as e:                # PDFs can be very odd. The normal reader then does this page.
                print(f"  warning: the layout of page {n} can't be read ({type(e).__name__})")
                last = None
    finally:
        pdf.close()               # Windows can't replace a file that is still open
    return result
