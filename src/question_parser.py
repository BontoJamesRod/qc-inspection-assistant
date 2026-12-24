"""Read lot sizes and defect counts out of a question, with code.

The model used to pass these numbers to the calculators. It could swap two
counts or drop one ("2 critical" became 0), and the old check only asked whether
a number appeared SOMEWHERE in the question. A wrong count can turn FAIL into
PASS, so these numbers are now read by fixed rules. Anything unclear returns a
problem to show the user. It is never guessed.
"""
import re

from read_numbers import LEVELS, UNITS, find_counts, find_lot_size  # noqa: F401  (used through this file)

WORDS = {"no": 0, "zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
# "2,000", "2000", "3.5k". Not part of a decimal such as "2.5" or a code such as "PO-88".
NUM = r"(?<![\w.,-])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?k?(?![\w]|[.,]\d)"


def to_int(text: str) -> int | None:
    text = text.lower().replace(",", "")
    if text in WORDS:
        return WORDS[text]
    value = float(text[:-1]) * 1000 if text.endswith("k") else float(text)
    return int(value) if value == int(value) else None
