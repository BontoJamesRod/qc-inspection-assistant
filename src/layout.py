"""Read pages with tables or columns in the right order.

A PDF only stores where each piece of text goes, in the order the program happened to save it.
So a table loses its headers, and two columns can come out mixed line by line.

    words and drawn lines, with their places
      -> tables with drawn lines, then columns and tables made with empty space only
      -> every table row as "Flaw: Oil stain; Zone A: Not allowed; Zone C: 6 mm", columns one after the other

A page with neither gives None, and the normal reader (loader.py) is used.
"""
import ctypes
import re
from dataclasses import dataclass, field
from statistics import median

import pypdfium2 as pdfium
import pypdfium2.raw as raw

NEAR = 3.0              # points; drawn lines closer than this are the same line
MAX_LINES = 3000        # more than this is a drawing, not a table
MARKER = re.compile(r"[•▪●○◦‣·*\-–]|\(?[0-9a-zA-Z]{1,2}[.)]|\d{1,2}\.\d{1,2}\.?")     # a bullet or a rule number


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


@dataclass
class Table:
    rows: list[list[str]]
    bold: list[list[bool]]
    xs: list[float] = field(default_factory=list)
    header: list[str] | None = None


# ---------- what is on the page ----------

def page_words(page) -> list[Item]:
    text_page = page.get_textpage()
    height = page.get_height()
    items, chars = [], []

    def flush():
        if chars:
            text = "".join(c[0] for c in chars)
            items.append(Item(chars[0][1], max(c[2] for c in chars), min(c[3] for c in chars), max(c[4] for c in chars),
                              text, chars[0][5], chars[0][6]))
            chars.clear()

    x, y = ctypes.c_double(), ctypes.c_double()
    flags = ctypes.c_int()
    for i in range(text_page.count_chars()):
        code = raw.FPDFText_GetUnicode(text_page, i)
        char = "-" if code == 2 else chr(code) if code < 0x110000 else ""       # 2 = a hyphen at the end of a line
        if not char.strip() or code < 32 and code != 2:
            flush()
            continue
        left, bottom, right, top = text_page.get_charbox(i, loose=True)
        raw.FPDFText_GetCharOrigin(text_page, i, x, y)
        size = max(1.0, top - bottom)
        base = height - y.value
        if chars and (abs(base - chars[-1][5]) > 0.3 * size or left - chars[-1][2] > 0.25 * size or left < chars[-1][1] - 1):
            flush()
        if chars:
            bold = chars[0][6]
        else:
            name = ctypes.create_string_buffer(100)
            raw.FPDFText_GetFontInfo(text_page, i, name, 100, flags)
            bold = raw.FPDFText_GetFontWeight(text_page, i) >= 600 or bool(re.search(rb"bold|black|heavy", name.value, re.I))
        chars.append((char, left, right, height - top, height - bottom, base, bold))
    flush()
    text_page.close()
    return items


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
            if end is not None and a <= end + NEAR:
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

def places(values: list[float]) -> list[float]:
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > NEAR:
            out.append(v)
    return out


def grids(across: list[tuple], down: list[tuple]) -> list[tuple]:
    """Lines that touch each other belong to one table."""
    groups = []
    for v in down:
        x, a, b = v
        touching = [h for h in across if a - NEAR <= h[0] <= b + NEAR and h[1] - NEAR <= x <= h[2] + NEAR]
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
    return " ".join(w.text for line in lines_of(words) for w in line)


def read_grid(across: list[tuple], down: list[tuple], words: list[Item]) -> tuple[Table, tuple] | None:
    xs, ys = places([v[0] for v in down]), places([h[0] for h in across])
    n_rows, n_cols = len(ys) - 1, len(xs) - 1
    if n_rows < 2 or n_cols < 2:
        return None
    # Cells with no line between them are one cell: "Cotton" next to both "Washing" and "Rubbing".
    owner = {(r, c): (r, c) for r in range(n_rows) for c in range(n_cols)}

    def find(cell):
        while owner[cell] != cell:
            cell = owner[cell]
        return cell

    for r in range(n_rows):
        for c in range(n_cols):
            my, mx = (ys[r] + ys[r + 1]) / 2, (xs[c] + xs[c + 1]) / 2
            if c + 1 < n_cols and not any(abs(v[0] - xs[c + 1]) <= NEAR and v[1] <= my <= v[2] for v in down):
                owner[find((r, c + 1))] = find((r, c))
            if r + 1 < n_rows and not any(abs(h[0] - ys[r + 1]) <= NEAR and h[1] <= mx <= h[2] for h in across):
                owner[find((r + 1, c))] = find((r, c))
    inside = {}
    for w in words:
        mx, my = (w.x0 + w.x1) / 2, (w.top + w.bottom) / 2
        r = next((r for r in range(n_rows) if ys[r] <= my < ys[r + 1]), None)
        c = next((c for c in range(n_cols) if xs[c] <= mx < xs[c + 1]), None)
        if r is not None and c is not None:
            inside.setdefault(find((r, c)), []).append(w)
    if len(inside) < 4:
        return None              # a box around some text, not a table
    texts = {cell: plain(ws) for cell, ws in inside.items()}
    bolds = {cell: all(w.bold for w in ws) for cell, ws in inside.items()}
    rows = [[texts.get(find((r, c)), "") for c in range(n_cols)] for r in range(n_rows)]
    bold = [[bolds.get(find((r, c)), False) for c in range(n_cols)] for r in range(n_rows)]
    for r in range(n_rows):      # a cell over several columns is written once, except in the header row
        for c in range(n_cols - 1, 0, -1):
            if r and find((r, c)) == find((r, c - 1)):
                rows[r][c] = ""
    return Table(rows, bold, xs), (xs[0], ys[0], xs[-1], ys[-1])


# ---------- table -> text ----------

def tidy(t: Table) -> None:
    keep = [i for i, r in enumerate(t.rows) if any(r)]
    t.rows, t.bold = [t.rows[i] for i in keep], [t.bold[i] for i in keep]
    used = [c for c in range(len(t.rows[0]) if t.rows else 0) if any(r[c] for r in t.rows)]
    t.rows, t.bold = [[r[c] for c in used] for r in t.rows], [[b[c] for c in used] for b in t.bold]


def find_header(t: Table) -> None:
    """The first row is the header if it is bold and the next isn't, or if only the rows below have numbers."""
    if t.header or len(t.rows) < 2 or len(t.rows[0]) < 2:
        return
    first, second = t.rows[0][1:], t.rows[1][1:]
    if not all(first):
        return
    first_bold, second_bold = all(t.bold[0][1:]), all(b for b, x in zip(t.bold[1][1:], second) if x)
    digits = lambda cells: any(re.search(r"\d", c) for c in cells)  # noqa: E731
    below = [digits(r[1:]) for r in t.rows[1:]]
    if (first_bold and not second_bold) or (
            first_bold == second_bold and len(first) >= 2 and not digits(first) and sum(below) > len(below) / 2):
        header = t.rows.pop(0)
        t.bold.pop(0)
        if len(set(header)) < len(header) and len(t.rows) > 1 and all(t.bold[0][1:]) and any(t.bold[0][1:]):
            under = t.rows.pop(0)                    # "Limit" over "Front" and "Back" -> "Limit Front", "Limit Back"
            t.bold.pop(0)
            header = [a if a == b else f"{a} {b}".strip() for a, b in zip(header, under)]
        t.header = header


def table_text(t: Table) -> str:
    out = []
    for row in t.rows:
        cells = [c for c in row if c]
        if len(cells) == 1:
            out.append(cells[0])
        elif t.header:
            out.append("; ".join(f"{h}: {c}" if h else c for h, c in zip(t.header, row) if c))
        else:
            out.append(f"{cells[0].rstrip(':')}: {cells[1]}" if len(row) == 2 else " | ".join(cells))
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
            if last and MARKER.fullmatch(last.text) and 0 <= w.x0 - last.x1 < 40:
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
    lists = sum(bool(cell) and bool(MARKER.match(plain(cell) + " ")) and " " in plain(cell)
                and bool(re.match(r"\S+ [A-Z]", plain(cell))) for col in columns[1:] for cell in col)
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


def spaced_table(rows: list[list[list[Item]]], group: list[list[Item]]) -> Table:
    """A table made with empty space. A line close under the last one continues the same row."""
    size = median(w.bottom - w.top for b in group for w in b)
    space = [min(w.top for w in b) - max(w.bottom for w in a) for a, b in zip(group, group[1:])]
    wrapped = bool(space) and max(space) - min(space) > 0.3 * size
    limit = (max(space) + min(space)) / 2 if wrapped else None
    merged = [[list(c) for c in rows[0]]]
    for gap, row in zip(space, rows[1:]):
        if (gap < limit) if wrapped else not row[0]:
            for cell, more in zip(merged[-1], row):
                cell.extend(more)
        else:
            merged.append([list(c) for c in row])
    return Table([[plain(c) for c in r] for r in merged], [[bool(c) and all(w.bold for w in c) for c in r] for r in merged],
                 [min(w.x0 for r in rows for w in r[c]) for c in range(len(rows[0]))])


def read_region(items: list[Item], found: list, depth: int = 0) -> list:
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
                    break
                if tall and is_text_columns(rows):
                    if columns and len(columns) == len(gaps) + 1:
                        for col, more in zip(columns, split(words, gaps)):
                            col.extend(more)
                    else:
                        out += [p for c in columns or [] for p in read_region(c, found, depth + 1)]
                        columns = split(words, gaps)
                    found.append("columns")
                elif both >= 3:
                    out += [p for c in columns or [] for p in read_region(c, found, depth + 1)]
                    columns = None
                    out.append(spaced_table(rows, part))
                    found.append("table")
                else:
                    break
                taken += len(part)
            out += [p for c in columns or [] for p in read_region(c, found, depth + 1)]
            if taken:
                i += taken
                continue
        for line in lines_of([w for w in all_bands[i] if not w.table]):
            out.append(" ".join(w.text for w in line))
        out += [w.table for w in all_bands[i] if w.table]
        i += 1
    return out


# ---------- the whole document ----------

def read_page(page) -> list | None:
    if page.get_rotation():
        return None
    words, found = page_words(page), []
    if not words:
        return None
    for across, down in grids(*drawn_lines(page)):
        result = read_grid(across, down, words)
        if result:
            table, (x0, y0, x1, y1) = result
            words = [w for w in words if not (x0 <= (w.x0 + w.x1) / 2 <= x1 and y0 <= (w.top + w.bottom) / 2 <= y1)]
            words.append(Item(x0, x1, y0, y1, "", y1, table=table))
            found.append("table")
    texts = join_markers([w for w in words if not w.table])
    parts = read_region(texts + [w for w in words if w.table], found)
    return parts if found else None


def read_layouts(pdf_path, skip: set[int] = frozenset()) -> dict[int, str]:
    """{page number: text} for the pages with tables or columns. skip = pages that are scans."""
    result, last = {}, None
    try:
        pdf = pdfium.PdfDocument(pdf_path)
    except pdfium.PdfiumError as e:
        raise ValueError(f"{pdf_path} can't be opened") from e
    try:
        for n in range(1, len(pdf) + 1):
            parts = None if n in skip else read_page(pdf[n - 1])
            for i, t in enumerate(parts or []):
                if isinstance(t, Table):
                    tidy(t)
                    find_header(t)
                    # A table that goes on at the top of the next page keeps its header.
                    if i == 0 and not t.header and last and last.header and t.rows and len(t.rows[0]) == len(last.header) \
                            and len(t.xs) == len(last.xs) and all(abs(a - b) <= 2 * NEAR for a, b in zip(t.xs, last.xs)):
                        t.header = last.header
            last = parts[-1] if parts and isinstance(parts[-1], Table) else None
            if parts:
                result[n] = "\n".join(filter(None, (table_text(p) if isinstance(p, Table) else p for p in parts)))
    finally:
        pdf.close()               # Windows can't replace a file that is still open
    return result
