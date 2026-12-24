"""Add and remove your own PDFs (used by the app).

    PDF bytes -> check -> save in data/my_docs/ -> chunk -> embed -> ChromaDB

Everything stays on this computer. Problems raise DocumentError with a message
the user can act on.
"""
import hashlib
import io
import re
import uuid

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from chunker import chunk_pages
from embedder import embed_texts
from loader import DOCS_DIR, MY_DOCS_DIR, load_pdf, scanned_pages
from store import delete_document, replace_document

MAX_MB = 25
MAX_PAGES = 300
MAX_SCANNED_PAGES = 60     # reading a scan takes about 2 seconds a page


class DocumentError(ValueError):
    """The PDF can't be used. The message says why."""


def safe_name(name: str) -> str:
    """A file name with no folders in it, and no brackets (citations use those)."""
    name = re.split(r"[\\/]", name)[-1]
    stem = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)
    stem = re.sub(r"[^\w\-. ()&']", "_", stem).strip(" .")
    if len(stem) > 80:       # two long names must not become the same name
        stem = f"{stem[:70].strip()} {hashlib.sha256(stem.encode()).hexdigest()[:8]}"
    return f"{stem or 'document'}.pdf"


def known_name(name: str) -> str:
    """Windows treats "Client.pdf" and "client.pdf" as one file, so the index must too."""
    return next((n for n in my_documents() if n.casefold() == name.casefold()), name)


def add_document(name: str, data: bytes, progress=None) -> dict:
    """Save and index one PDF. Returns {"source", "pages", "skipped", "scanned", "unclear"}.

    progress(done, total) is called while scanned pages are read."""
    source = known_name(safe_name(name))
    if (DOCS_DIR / source).exists():
        raise DocumentError(f"{source} has the same name as a sample document. Rename the file and try again.")
    if len(data) > MAX_MB * 1_000_000:
        raise DocumentError(f"{source} is over {MAX_MB} MB.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError(f"{source} needs a password. Save a copy without one and try again.")
        total = len(reader.pages)
        n_scans = len(scanned_pages(reader)) if total <= MAX_PAGES else 0
    except (PyPdfError, OSError, ValueError, KeyError) as e:
        if isinstance(e, DocumentError):
            raise
        raise DocumentError(f"{source} can't be read. It may be damaged, or not really a PDF.") from e
    if total > MAX_PAGES:
        raise DocumentError(f"{source} has {total} pages. The limit is {MAX_PAGES}.")
    if n_scans > MAX_SCANNED_PAGES:
        raise DocumentError(f"{source} has {n_scans} scanned pages. The limit is {MAX_SCANNED_PAGES}, because "
                            "reading scans is slow. Split the file and add the parts.")

    MY_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    draft = MY_DOCS_DIR / f"{uuid.uuid4().hex}.part"       # the old version stays until the new one works
    draft.write_bytes(data)
    try:
        pages = [{**p, "source": source} for p in load_pdf(draft, progress)]
        if not pages:
            raise DocumentError(f"{source} has no text that can be read. The pages may be blank, or the scan too unclear.")
        chunks = chunk_pages(pages)
        vectors = embed_texts([c["text"] for c in chunks])
        try:                                     # the file first: if it is locked, nothing has changed yet
            draft.replace(MY_DOCS_DIR / source)
        except OSError as e:
            raise DocumentError(f"{source} is open in another program. Close it there and try again.") from e
        replace_document(source, chunks, vectors)
    except DocumentError:
        raise
    except (PyPdfError, KeyError, ValueError) as e:
        raise DocumentError(f"{source} can't be read. It may be damaged.") from e
    finally:
        draft.unlink(missing_ok=True)
    return {"source": source, "pages": len(pages), "skipped": total - len(pages),
            "scanned": sum(p["scanned"] for p in pages), "unclear": sum(p["unclear"] for p in pages)}


def my_documents() -> list[str]:
    return sorted(p.name for p in MY_DOCS_DIR.glob("*.pdf"))


def remove_document(source: str) -> None:
    """Only your own documents can be removed, never the samples."""
    if source in my_documents():
        try:
            (MY_DOCS_DIR / source).unlink()
        except OSError as e:
            raise DocumentError(f"{source} is open in another program. Close it there and try again.") from e
        delete_document(source)
