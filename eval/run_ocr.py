"""How well are scanned pages read? Turns the sample documents into fake scans.

    python eval/run_ocr.py          (a few minutes) -> eval/results_ocr.md

The true text is known, so words and numbers can be compared. These are simulated scans:
real ones can also have stamps, handwriting, folds and shadows.
"""
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from collections import Counter
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import ocr  # noqa: E402
from loader import DOCS_DIR, load_pdf  # noqa: E402



def noisy(im: Image.Image, amount: float) -> Image.Image:
    a = np.asarray(im, dtype=float) + np.random.default_rng(0).normal(0, amount, np.asarray(im).shape)
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def low_quality(im: Image.Image, dpi: int) -> Image.Image:
    small = im.resize([s * dpi // ocr.DPI for s in im.size], Image.LANCZOS)
    return small.resize(im.size, Image.BICUBIC)


SCANS = {
    "Clean": lambda im: im,
    "Tilted 2 degrees, grainy": lambda im: noisy(im.rotate(2, expand=True, fillcolor="white"), 15),
    "Blurry, grainy": lambda im: noisy(im.filter(ImageFilter.GaussianBlur(2)), 15),
    "Low quality (75 dpi)": lambda im: low_quality(im, 75),
    "Very low quality (50 dpi)": lambda im: low_quality(im, 50),
    "Upside down": lambda im: im.rotate(180),
    "Sideways, turned left": lambda im: im.rotate(90, expand=True),
    "Sideways, turned right": lambda im: im.rotate(-90, expand=True),
}


def tokens(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)*|[a-z]+", text.lower())


def compare(truth: list[str], read: list[str]) -> np.ndarray:
    """[words right and in the right order, words, numbers right, numbers, numbers that are not on the page]"""
    num = lambda c: Counter({k: v for k, v in c.items() if k[0].isdigit()})  # noqa: E731
    a, b = num(Counter(truth)), num(Counter(read))
    in_order = sum(m.size for m in SequenceMatcher(None, truth, read, autojunk=False).get_matching_blocks())
    return np.array([in_order, len(truth), (a & b).total(), a.total(), (b - a).total()])


def sample_pages() -> list[tuple]:
    pages = []
    for path in sorted(DOCS_DIR.glob("*.pdf")):
        pdf = pdfium.PdfDocument(path)
        for p in load_pdf(path):
            pages.append((tokens(p["text"]), Image.fromarray(ocr.page_image(pdf[p["page"] - 1])[:, :, ::-1])))
        pdf.close()
    return pages


def measure(name: str) -> str:
    total, unclear = np.zeros(5, int), 0
    pages = sample_pages()
    for truth, image in pages:
        words = ocr.find_words(np.ascontiguousarray(np.asarray(SCANS[name](image))[:, :, ::-1]))
        clear = [w for w in words if w[2] >= ocr.MIN_CONFIDENCE]
        unclear += len(words) - len(clear)
        total += compare(truth, tokens(ocr.join_lines(clear)))
    w, wn, n, nn, extra = total
    return f"| {name} | {w / wn:.1%} | {n}/{nn} ({n / nn:.1%}) | {extra} | {unclear} |"


def main() -> None:
    lines = ["| Scan | Words right and in order | Numbers right | Wrong numbers added | Unclear pieces left out |",
             "|---|---|---|---|---|"]
    start = time.time()
    with ProcessPoolExecutor(3) as pool:
        for line in pool.map(measure, SCANS):
            lines.append(line)
            print(line, flush=True)
    print(f"{time.time() - start:.0f} s")
    (Path(__file__).parent / "results_ocr.md").write_text(
        f"# Reading scanned pages\n\n{len(sample_pages())} pages of the sample documents, turned into simulated "
        "scans. Real scans can also have stamps, handwriting, folds and shadows, so expect worse there.\n\n"
        + "\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
