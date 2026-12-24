"""Adding and removing PDFs, in a temporary folder and database:
    python tests/test_library.py
Needs the embedding model (downloaded on first use), but not Ollama.
"""
import sys
import tempfile
from pathlib import Path

from fpdf import FPDF

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import library  # noqa: E402
import store  # noqa: E402
from retrieve import retrieve  # noqa: E402

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def pdf(*pages: str) -> bytes:
    doc = FPDF()
    doc.set_font("Helvetica")
    for text in pages:
        doc.add_page()
        if text:
            doc.multi_cell(0, 8, text)
    return bytes(doc.output())


def refused(name: str, data: bytes, word: str) -> bool:
    try:
        library.add_document(name, data)
    except library.DocumentError as e:
        return word in str(e)
    return False


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    library.MY_DOCS_DIR = Path(tmp) / "my_docs"
    store.DB_DIR = Path(tmp) / "db"              # never the real database

    r = library.add_document("../../Client [A].PDF", pdf("Buttons must be navy blue.", ""))
    check("folders and brackets are removed from the name", r["source"] == "Client _A_.pdf")
    check("saved inside my_docs only", library.my_documents() == ["Client _A_.pdf"])
    check("empty pages are reported", (r["pages"], r["skipped"]) == (1, 1))
    found = retrieve("What color are the buttons?")
    check("can be searched, with its page", (found[0]["source"], found[0]["page"]) == ("Client _A_.pdf", 1))

    library.add_document("Client [A].pdf", pdf("Buttons must be dark green."))
    texts = [c["text"] for c in retrieve("What color are the buttons?")]
    check("a new version replaces the old one", len(texts) == 1 and "green" in texts[0])

    library.add_document("client [a].pdf", pdf("Buttons must be red."))
    texts = [c["text"] for c in retrieve("What color are the buttons?")]
    check("the same name in small letters is the same document", len(texts) == 1 and "red" in texts[0]
          and library.my_documents() == ["Client _A_.pdf"])
    with (library.MY_DOCS_DIR / "Client _A_.pdf").open("rb"):
        if sys.platform == "win32":           # only Windows locks an open file
            check("an open file: replacing is refused", refused("Client [A].pdf", pdf("Buttons must be pink."), "another program"))
            check("and nothing changed", "red" in retrieve("What color are the buttons?")[0]["text"])
            try:
                library.remove_document("Client _A_.pdf")
                check("an open file: removing is refused", False)
            except library.DocumentError:
                check("an open file: removing is refused", "red" in retrieve("What color are the buttons?")[0]["text"])
    check("two long names stay different", library.safe_name("a" * 90 + "1.pdf") != library.safe_name("a" * 90 + "2.pdf"))

    size = store.get_client().get_max_batch_size()
    many = [{"id": f"big_{i}", "text": f"line {i}", "source": "big.pdf", "page": 1} for i in range(size + 5)]
    store.replace_document("big.pdf", many, [[1.0] + [0.0] * 383] * len(many))
    count = lambda: len(store.get_collection().get(where={"source": "big.pdf"}, include=[])["ids"])  # noqa: E731
    check("a very large document can be stored", count() == size + 5)
    store.replace_document("big.pdf", many[:3], [[1.0] + [0.0] * 383] * 3)
    check("a shorter version leaves nothing behind", count() == 3)
    store.delete_document("big.pdf")

    check("not a PDF", refused("x.pdf", b"hello", "can't be read"))
    check("scan with no text", refused("scan.pdf", pdf(""), "scan"))
    check("sample names are protected", refused("aql_sampling_guide.pdf", pdf("hi"), "same name"))
    check("failed uploads leave nothing behind", [p.name for p in library.MY_DOCS_DIR.iterdir()] == ["Client _A_.pdf"])

    library.remove_document("Client _A_.pdf")
    check("removed from disk and search", not library.my_documents() and not retrieve("buttons"))

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
