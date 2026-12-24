"""Show the real page of a document, and mark a rule on it.

    page_image()   PDF page -> PNG
    find_text()    where a text stands on the page, as boxes in percent of the page

A scan is a picture without text, so nothing can be marked there. The page is still shown.
"""
import io
import threading
from contextlib import contextmanager
from pathlib import Path

import pypdfium2 as pdfium

from loader import DOCS_DIR, MY_DOCS_DIR

WIDTH = 1200                    # pixels: sharp on a laptop, and small enough to be quick
PDFIUM = threading.Lock()       # the PDF library can only do one thing at a time; two at once can crash it


class PageError(ValueError):
    pass


def files() -> dict[str, Path]:
    """Every document by name. Only names in this list are ever opened, so a made-up path can't be."""
    return {p.name: p for folder in (MY_DOCS_DIR, DOCS_DIR) for p in sorted(folder.glob("*.pdf"))}


@contextmanager
def opened(source: str):
    path = files().get(source)
    if not path:
        raise PageError("This document isn't here any more.")
    if not PDFIUM.acquire(timeout=8):
        raise PageError("A document is being read right now. Try again when it is finished.")
    try:
        try:
            pdf = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as e:
            raise PageError("This document can't be opened.") from e
        try:
            yield pdf
        finally:
            pdf.close()
    finally:
        PDFIUM.release()


def get_page(pdf, page: int):
    if not 1 <= page <= len(pdf):
        raise PageError(f"This document has {len(pdf)} pages.")
    return pdf[page - 1]


def page_count(source: str) -> int:
    with opened(source) as pdf:
        return len(pdf)


def page_image(source: str, page: int) -> bytes:
    with opened(source) as pdf:
        p = get_page(pdf, page)
        width, height = p.get_size()
        image = p.render(scale=min(WIDTH / width, 3000 / height)).to_pil()
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()


def find_text(source: str, page: int, text: str) -> list[dict]:
    """One box for each line of the text. Spaces and line breaks don't have to be the same."""
    wanted = "".join(text.split())
    with opened(source) as pdf:
        p = get_page(pdf, page)
        if not wanted or p.get_rotation():
            return []
        content = p.get_textpage()
        characters = [(c, i) for i, c in enumerate(content.get_text_range()) if not c.isspace()]
        at = "".join(c for c, _ in characters).find(wanted)
        if at < 0:
            return []
        first, last = characters[at][1], characters[at + len(wanted) - 1][1]
        left0, bottom0, right0, top0 = p.get_bbox()
        width, height = right0 - left0, top0 - bottom0
        lines: list[list[float]] = []
        for n in range(content.count_rects(first, last - first + 1)):
            left, bottom, right, top = content.get_rect(n)
            if lines and abs(lines[-1][1] - bottom) < 4:              # more words of the same line
                line = lines[-1]
                lines[-1] = [min(line[0], left), min(line[1], bottom), max(line[2], right), max(line[3], top)]
            else:
                lines.append([left, bottom, right, top])
        return [{"left": round((l - left0) / width * 100, 2), "top": round((top0 - t) / height * 100, 2),
                 "width": round((r - l) / width * 100, 2), "height": round((t - b) / height * 100, 2)} for l, b, r, t in lines]
