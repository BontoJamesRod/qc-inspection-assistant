"""Read the text of scanned pages (OCR), on this computer only.

    PDF page -> picture -> RapidOCR finds words -> put them back into lines

Only pages without any text come here. OCR can misread a number, so a page read
this way is marked as a scan, and pieces it isn't sure about become "(unclear)".
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium

DPI = 200
MAX_SIDE = 3000          # pixels; a huge page would use too much memory
THREADS = 4              # leaves the rest of the computer usable
MIN_CONFIDENCE = 0.80    # text below this is not trusted
UNCLEAR = "(unclear)"


@lru_cache(maxsize=1)
def engine():
    from rapidocr import RapidOCR      # slow to import, so only when a scan needs it
    return RapidOCR(params={"Global.log_level": "error", "EngineConfig.onnxruntime.intra_op_num_threads": THREADS})


def page_image(page) -> np.ndarray:
    scale = min(DPI / 72, MAX_SIDE / max(page.get_size()))
    return page.render(scale=scale).to_numpy()[:, :, :3]


def _find(image: np.ndarray) -> list[tuple]:
    r = engine()(image, use_det=True, use_cls=True, use_rec=True)
    if r.boxes is None or r.txts is None:
        return []
    return list(zip(r.boxes, r.txts, r.scores))


def _size(box) -> tuple[float, float]:
    """(width, height) of the upright rectangle around a box."""
    return tuple(np.ptp(box, axis=0))


def _is_upside_down(image: np.ndarray, words: list[tuple]) -> bool:
    """The engine turns each word itself, so its text looks fine on an upside-down page, but
    the lines come out in reverse. Reading a few pieces both ways shows which way is up."""
    votes = 0
    for box, _, _ in sorted(words, key=lambda w: -_size(w[0])[0])[:5]:
        (x0, y0), (x1, y1) = np.maximum(box.min(axis=0), 0).astype(int), box.max(axis=0).astype(int) + 1
        crop = image[y0:y1, x0:x1]
        up, down = (engine()(np.ascontiguousarray(c), use_det=False, use_cls=False, use_rec=True).scores
                    for c in (crop, crop[::-1, ::-1]))
        votes += 1 if (down or [0])[0] > (up or [0])[0] else -1
    return votes > 0


def find_words(image: np.ndarray) -> list[tuple]:
    """[(box, text, confidence)], box = 4 corners. Sideways and upside-down pages are turned first."""
    words = _find(image)
    if words and np.median([h / max(1, w) for w, h in (_size(b) for b, _, _ in words)]) > 1:
        image = np.ascontiguousarray(np.rot90(image))
        words = _find(image)
    if words and _is_upside_down(image, words):
        words = _find(np.ascontiguousarray(image[::-1, ::-1]))
    return words


def join_lines(words: list[tuple]) -> str:
    """Words on the same height form one line, left to right, so table rows stay together."""
    if not words:
        return ""
    # A tilted page: measure the slope on the widest pieces of text and undo it.
    wide = sorted(words, key=lambda w: w[0][0][0] - w[0][1][0])[:10]
    slope = float(np.median([(b[1][1] - b[0][1]) / max(1.0, b[1][0] - b[0][0]) for b, _, _ in wide]))
    placed = []
    for box, text, _ in words:
        x, y = np.mean(box, axis=0)
        placed.append((y - slope * x, box[0][0], abs(box[3][1] - box[0][1]), text))
    placed.sort()
    lines, last = [], None
    for y, x, height, text in placed:
        if last is None or y - last > 0.5 * height:
            lines.append([])
        lines[-1].append((x, text))
        last = y
    return "\n".join(" ".join(t for _, t in sorted(line)) for line in lines)


def page_text(words: list[tuple]) -> dict:
    marked = [(b, t if score >= MIN_CONFIDENCE else UNCLEAR, score) for b, t, score in words]
    unclear = sum(t == UNCLEAR for _, t, _ in marked)
    return {"text": join_lines(marked) if unclear < len(marked) else "", "unclear": unclear}


def read_scans(pdf_path: Path, page_numbers: list[int], progress=None) -> dict[int, dict]:
    """{page number: {"text", "unclear"}}. unclear = pieces of text that couldn't be read with
    confidence. The text says "(unclear)" there, so a sentence never looks complete when it isn't.
    A page with nothing readable has no text.

    progress(done, total) is called after each page."""
    result = {}
    try:
        pdf = pdfium.PdfDocument(pdf_path)
    except pdfium.PdfiumError as e:
        raise ValueError(f"{pdf_path.name} can't be opened") from e
    try:
        for done, n in enumerate(page_numbers, start=1):
            words = find_words(page_image(pdf[n - 1]))
            result[n] = page_text(words)
            if progress:
                progress(done, len(page_numbers))
    finally:
        pdf.close()               # Windows can't replace a file that is still open
    return result
