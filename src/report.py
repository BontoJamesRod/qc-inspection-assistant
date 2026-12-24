"""Save the work: an inspection report (PDF) and the chat (Markdown).

    make_report()      checks one inspection with the calculator (tools.py)
    inspection_pdf()   turns that into a PDF
    chat_markdown()    turns the conversation into a readable text file

Everything is made in memory and given to the browser as a download.
Nothing is written to disk here and nothing is sent anywhere.

Letters and symbols: the fonts built into every PDF reader only know Western
European letters. For other text (Chinese names, "≤", emoji) we borrow fonts
that are already on this computer. A character that no font can show is written
as its code, like [U+1F600], and the report says so. Text is never dropped.
"""
import logging
import os
import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont
from fpdf import FPDF

from tools import AQL_SOURCE, DEFAULT_LEVEL, aql_sample_plan, aql_text, judge_inspection

logging.getLogger("fontTools.subset").setLevel(logging.ERROR)     # harmless notes about font details

LEVELS = ("critical", "major", "minor")


# ---------- the inspection ----------

def make_report(reference: str, inspector: str, day: date, lot_size: int,
                critical: int, major: int, minor: int, notes: str,
                level: str = DEFAULT_LEVEL, major_aql: float = 2.5, minor_aql: float = 4.0) -> dict:
    """Everything the PDF shows. Raises ToolError when the calculator refuses, so there is no report then."""
    aqls = {"major": major_aql, "minor": minor_aql}
    verdict = judge_inspection(lot_size, critical, major, minor, level, aqls)
    plan = aql_sample_plan(lot_size, level, aqls)
    kind = "Special" if level.startswith("S") else "General"
    table = (f"{AQL_SOURCE['source']}, page {AQL_SOURCE['page']}" if plan["from_guide"] else
             "the general ISO 2859-1 / ANSI Z1.4 table (single sampling, normal inspection), not the company's guide")
    found = {"critical": critical, "major": major, "minor": minor}
    return {
        "reference": reference, "inspector": inspector, "date": day, "notes": notes,
        "lot_size": lot_size, "sample_size": verdict["sample_size"], "result": verdict["result"],
        "failed_levels": verdict["failed_levels"],
        "levels": [{"level": name, "aql": aql_text(plan[name]["aql"]), "found": found[name],
                    "sample": plan[name]["sample_size"], "accept": plan[name]["accept"], "reject": plan[name]["reject"],
                    "ok": name not in verdict["failed_levels"]} for name in LEVELS],
        "source": f"{table} ({kind} Inspection Level {level}, lots of {plan['lot_range']})",
    }


def sample_text(report: dict) -> str:
    """"125 units", or one size for each defect level when the table gives different ones."""
    sizes = {r["level"]: f"{r['sample']:,} units" for r in report["levels"]}
    return sizes["major"] if len(set(sizes.values())) == 1 else ", ".join(f"{name} {size}" for name, size in sizes.items())


def reason(report: dict) -> str:
    """Why it passed or failed, in one line."""
    if report["failed_levels"]:
        return f"Too many defects: {', '.join(report['failed_levels'])}."
    return "All defect counts are within the limits."


def file_name(report: dict) -> str:
    """A safe file name: "PO 12/7" on 24 December becomes inspection_PO-12-7_2026-12-24.pdf."""
    safe = re.sub(r"[^A-Za-z0-9]+", "-", report["reference"]).strip("-")[:40].strip("-")
    return "_".join(filter(None, ["inspection", safe, report["date"].isoformat()])) + ".pdf"


# ---------- fonts ----------

FONT_FOLDERS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"),
                Path("/usr/share/fonts/truetype/dejavu")]
MAIN_FONTS = [("arial.ttf", "arialbd.ttf"), ("Arial.ttf", "Arial Bold.ttf"),
              ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")]
# Tried in this order for what the main font doesn't have
EXTRA_FONTS = ["segoeui.ttf", "seguisym.ttf", "msyh.ttc", "malgun.ttf", "LeelawUI.ttf",
               "ebrima.ttf", "simsunb.ttf", "SimsunExtG.ttf", "Arial Unicode.ttf"]
# They only change how a neighbour looks, or can't be seen at all
INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufe00-\ufe0f\ufeff]")


def find_font(name: str) -> Path | None:
    return next((folder / name for folder in FONT_FOLDERS if (folder / name).is_file()), None)


@lru_cache
def characters_in(font: Path) -> frozenset[int]:
    """The code of every character a font can show. An unreadable font shows nothing."""
    try:
        if font.suffix.lower() == ".ttc":
            with TTCollection(font, lazy=True) as fonts:
                return frozenset(fonts[0].getBestCmap() or ())
        with TTFont(font, lazy=True) as f:
            return frozenset(f.getBestCmap() or ())
    except Exception:
        return frozenset()


def needs_joining(char: str) -> bool:
    """Right-to-left and Indic letters change shape or order next to each other. We can't do that, and
    letters in the wrong order are worse than an honest code."""
    return unicodedata.bidirectional(char) in ("R", "AL", "AN") or "\u0900" <= char <= "\u0dff"


def clean(text: str) -> str:
    """One way of writing each letter, no invisible characters, tabs as spaces."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\t", "    ").replace("\u2028", "\n").replace("\u2029", "\n")
    text = INVISIBLE.sub("", text)
    return "".join(c if c == "\n" or unicodedata.category(c) != "Cc" else " " for c in text)


def fits_basic_font(text: str) -> bool:
    try:
        text.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


class ReportPDF(FPDF):
    """A page with a footer, and the fonts that this report's text needs."""

    def __init__(self, text: str):
        super().__init__(format="A4")
        self.core_fonts_encoding = "cp1252"           # adds curly quotes, long dashes and the euro sign
        self.main = "Helvetica"
        self.missing: list[str] = []                  # characters written as a code
        self.set_margins(18, 16)
        self.set_auto_page_break(True, margin=20)
        self.alias_nb_pages("{{number of pages}}")
        needed = {c for c in clean(text) if not c.isspace()}
        if not fits_basic_font("".join(needed)):
            self.add_fonts(needed)

    def add_fonts(self, needed: set[str]) -> None:
        """Use a font from this computer, plus extra ones only for the characters it doesn't have."""
        left = {c for c in needed if not needs_joining(c)}
        pair = next(((r, b) for regular, bold in MAIN_FONTS
                     if (r := find_font(regular)) and (b := find_font(bold)) and characters_in(r)), None)
        if pair:
            self.main = "main"
            self.add_font("main", "", pair[0])
            self.add_font("main", "B", pair[1])
            left -= {c for c in left if ord(c) in characters_in(pair[0])}
            extra = []
            for name in EXTRA_FONTS:
                if left and (path := find_font(name)) and (got := {c for c in left if ord(c) in characters_in(path)}):
                    self.add_font(name, "", path)
                    extra.append(name)
                    left -= got
            self.set_fallback_fonts(extra, exact_match=False)
        else:
            left = {c for c in left if not fits_basic_font(c)}
        self.missing = sorted(left | {c for c in needed if needs_joining(c)})

    def showable(self, text: str) -> str:
        """The text with every character we can't show replaced by its code."""
        text = clean(text)
        for c in self.missing:
            text = text.replace(c, f"[U+{ord(c):04X}]")
        return text

    def write_text(self, text: str, size: float = 10.5, bold: bool = False, height: float = 5.5) -> None:
        """Wraps long lines and long words, and continues on a new page."""
        self.set_font(self.main, "B" if bold else "", size)
        self.multi_cell(0, height, self.showable(text), align="L", new_x="LMARGIN", new_y="NEXT")

    def heading(self, text: str) -> None:
        if self.will_page_break(20):                  # never a heading alone at the bottom
            self.add_page()
        self.ln(5)
        self.write_text(text, size=12, bold=True, height=7)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font(self.main, "", 8.5)
        self.set_text_color(100)
        self.cell(0, 5, f"Page {self.page_no()} of {self.str_alias_nb_pages}", align="L")
        self.set_text_color(0)


# ---------- the PDF ----------

def inspection_pdf(report: dict) -> tuple[bytes, list[str]]:
    """The PDF, and the characters that had to be written as a code."""
    pdf = ReportPDF(report["reference"] + report["inspector"] + report["notes"])
    pdf.set_title("Inspection report")
    pdf.add_page()
    pdf.write_text("Inspection report", size=20, bold=True, height=10)
    pdf.ln(3)

    # The word says it, the colour only helps
    pdf.set_fill_color(*((22, 110, 60) if report["result"] == "PASS" else (170, 30, 30)))
    pdf.set_text_color(255)
    pdf.set_font(pdf.main, "B", 22)
    pdf.cell(38, 16, report["result"], align="C", fill=True)
    pdf.set_font(pdf.main, "", 11.5)
    pdf.cell(0, 16, f"  {reason(report)}", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.set_fill_color(255)
    pdf.ln(5)

    day = report["date"]
    details = [("Product / order", report["reference"]),
               ("Inspector", report["inspector"]),
               ("Date", f"{day.day} {day:%B %Y}"),
               ("Lot size", f"{report['lot_size']:,} units"),
               ("Sample size", sample_text(report))]
    for label, value in details:
        if value.strip():
            pdf.set_font(pdf.main, "B", 10.5)
            pdf.cell(40, 6.5, label)
            pdf.set_font(pdf.main, "", 10.5)
            pdf.multi_cell(0, 6.5, pdf.showable(" ".join(value.split())), align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.heading("Defects found in the sample")
    pdf.set_font(pdf.main, "", 10.5)
    with pdf.table(col_widths=(30, 18, 20, 26, 26, 32), line_height=7.5, borders_layout="HORIZONTAL_LINES",
                   text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT")) as table:
        table.row(["Defect level", "AQL", "Found", "Accept up to", "Reject from", "Result"])
        for r in report["levels"]:
            table.row([r["level"].capitalize(), str(r["aql"]), str(r["found"]), str(r["accept"]), str(r["reject"]),
                       "OK" if r["ok"] else "Too many"])

    if report["notes"].strip():
        pdf.heading("Defects and notes")
        pdf.write_text(report["notes"].strip())

    pdf.heading("About this result")
    pdf.write_text(f"Source of the limits: {report['source']}.", size=9.5, height=5)
    pdf.write_text("This result was calculated by code from the AQL table, not by an AI model. The inspector should "
                   f"check the numbers and the result. It is only valid for this inspected sample: "
                   f"{sample_text(report)}.", size=9.5, height=5)
    if pdf.missing:
        pdf.write_text("Some characters could not be shown in this PDF. They are written as codes, like "
                       f"[U+{ord(pdf.missing[0]):04X}].", size=9.5, bold=True, height=5)
    return bytes(pdf.output()), pdf.missing


# ---------- the chat ----------

def answer_warnings(message: dict) -> list[str]:
    """What the user should check in an answer. Shown on the page and in the saved chat."""
    warnings = [f"Check citation {c['source']} p.{c['page']}: {c['note']}"
                for c in message["checks"] if c["status"] != "ok"]
    # Warn about cited pages only; without citations, about every page the answer was built from
    cited = {(c["source"], c["page"]) for c in message["checks"]}
    scans = [f"{s['source']} p.{s['page']}" for s in message["sources"]
             if s["scanned"] and (not cited or (s["source"], s["page"]) in cited)]
    if scans:
        warnings.append(f"Read from a scan: {', '.join(scans)}. Check numbers against the original page.")
    return warnings


def plain(text: str) -> str:
    """Text that must look in Markdown exactly as it was typed: "2 * 3" must not turn into italics."""
    text = re.sub(r"([\\`*\[\]<>#|~$&])", r"\\\1", text)
    text = re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", text)                  # aql_guide.pdf is safe as it is
    text = re.sub(r"(?m)^(\s*)([-+=])", r"\1\\\2", text)              # lists and lines
    return re.sub(r"(?m)^(\s*\d+)([.)])(?=\s|$)", r"\1\\\2", text)    # "1. " would become a list


def formatted(text: str) -> str:
    """An answer keeps its bold text and lists, but can't add headings, pictures or HTML to the file."""
    text = re.sub(r"<(?=[A-Za-z/!?])", r"\\<", text).replace("![", r"!\[")
    return re.sub(r"(?m)^(\s*)(#+(?=\s|$)|=+\s*$|-+\s*$)", r"\1\\\2", text)


def quote(text: str) -> str:
    """Every line starts with ">", with its own line break kept."""
    return "\n".join(f"> {line}  " for line in text.splitlines())


def chat_markdown(messages: list[dict], day: date) -> str:
    """The conversation as a readable file: questions, answers, rules and sources."""
    parts = ["# QC Inspection Assistant: saved chat",
             f"Saved on {day.isoformat()}. Check important answers against the source pages."]
    number = 0
    for i, m in enumerate(messages):
        if m["role"] == "user":
            number += 1
            parts += [f"## Question {number}", quote(plain(m["content"]))]
            if i + 1 == len(messages) or messages[i + 1]["role"] == "user":
                parts.append("*This question had no answer yet when the chat was saved.*")
            continue
        if m["understood"] != m["question"]:
            parts.append(f"**Understood as:** {plain(m['understood'])}")
        parts += ["**Answer**", formatted(m["content"])]
        if rule := m["rule"]:
            parts += [f"**The rule in full** ({plain(rule['source'])}, p.{rule['page']}):", quote(plain(rule["text"]))]
        parts += [f"**Warning:** {plain(w)}" for w in answer_warnings(m)]
        if m["sources"]:
            if not m["checks"]:
                parts.append("The answer has no inline citation. Check the sources below.")
            parts += ["**Sources**", "\n".join(
                f"- {plain(s['source'])}, page {s['page']}" + (" (read from a scan)" if s["scanned"] else "")
                for s in m["sources"])]
    return "\n\n".join(parts) + "\n"
