"""The web server, with a temporary database and without Ollama:
    python tests/test_server.py
"""
import json
import sys
import tempfile
from pathlib import Path

import ollama
from fpdf import FPDF
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import inspections  # noqa: E402
import library  # noqa: E402
import page_view  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402
from chunker import chunk_pages  # noqa: E402
from embedder import embed_texts  # noqa: E402
from loader import load_folder  # noqa: E402

passed = failed = 0
GARMENT = "garment_inspection_checklist.pdf"


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def small_pdf(text: str) -> bytes:
    doc = FPDF()
    doc.set_font("Helvetica")
    doc.add_page()
    doc.multi_cell(0, 6, text)
    return bytes(doc.output())


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    folder = Path(folder)
    inspections.DB_FILE, server.FEEDBACK_FILE = folder / "test.db", folder / "feedback" / "feedback.jsonl"
    store.DB_DIR = folder / "chroma"
    library.MY_DOCS_DIR = page_view.MY_DOCS_DIR = folder / "my_docs"
    chunks = chunk_pages(load_folder())
    store.rebuild_collection(chunks, embed_texts([c["text"] for c in chunks]))
    web = TestClient(server.app, base_url="http://localhost:8501", headers={"X-QC-App": "1"})
    stranger = TestClient(server.app, base_url="http://localhost:8501")

    # ---------- who may do what ----------
    r = web.get("/")
    check("the page opens", r.status_code == 200 and "QC Inspection Assistant" in r.text)
    check("nothing from outside can load", "default-src 'self'" in r.headers["content-security-policy"])
    check("no page file asks another website for anything",
          not any("https://" in p.read_text(encoding="utf-8") for p in server.WEB.glob("*.*")))
    check("another website can't change anything", stranger.post("/api/inspections", json={"reference": "x", "lot_size": 600}).status_code == 403
          and stranger.delete(f"/api/documents/{GARMENT}").status_code == 403 and web.get("/api/inspections").json() == [])
    check("another host name is refused", web.get("/api/inspections", headers={"host": "evil.example"}).status_code == 400)
    check("files outside web/ can't be read", web.get("/..%2fsrc%2fserver.py").status_code == 404 and web.get("/%2e%2e/README.md").status_code == 404)

    # ---------- inspections ----------
    r = web.post("/api/inspections", json={"reference": "PO-1042", "product": "Shirts", "lot_size": 2000})
    n = r.json()["id"]
    check("an inspection is made", r.status_code == 201 and r.json()["sample_size"] == 125)
    check("a mistake gives a message", web.post("/api/inspections", json={"reference": "x", "lot_size": 0}).json()["error"].startswith("Lot size"))
    check("an unfinished inspection has no report", web.get(f"/api/inspections/{n}/report.pdf").status_code == 400)
    d = web.post(f"/api/inspections/{n}/defects", json={"name": "Hole", "level": "major", "count": 7}).json()["defects"][0]["id"]
    r = web.patch(f"/api/defects/{d}", json={"by": 1}).json()
    check("one more defect changes the result", r["result"] == "FAIL")
    r = web.get(f"/api/inspections/{n}/report.pdf")
    check("the report is a PDF with a good name", r.content.startswith(b"%PDF") and "inspection_PO-1042-Shirts_" in r.headers["content-disposition"])
    check("a missing inspection is a 404", web.get("/api/inspections/999").status_code == 404)
    check("broken data gives a message", web.post("/api/inspections", content=b"{").status_code == 400
          and web.post("/api/inspections", content=b"[1]").status_code == 400 and web.patch(f"/api/defects/{d}", json={}).status_code == 400)
    r = web.get("/api/plan?lot_size=600&level=II&major_aql=2.5&minor_aql=4").json()
    check("the sample is shown before starting", r["sample_size"] == 80 and r["major"]["accept"] == 5 and r["from_guide"])
    check("a lot size that isn't a number", web.get("/api/plan?lot_size=abc&major_aql=2.5&minor_aql=4").status_code == 400)
    check("an inspection can be deleted", web.request("DELETE", f"/api/inspections/{n}").json() == {"removed": True})

    # ---------- rules and pages ----------
    rules = web.get("/api/rules").json()
    seams = next(r for r in rules if r["name"] == "Open seams")
    check("the rules can be picked", seams["number"] == "3.1" and seams["levels"] == ["major", "minor"] and seams["page"] == 2)
    check("the AQL guide isn't in the list of defects", all(r["source"] != "aql_sampling_guide.pdf" for r in rules))
    marked = [r["name"] for r in rules if web.post("/api/find", json=r).json()["boxes"]]
    check("every rule can be marked on its page", len(marked) == len(rules))
    r = web.post("/api/find", json=seams).json()
    check("a rule of two lines gets two boxes, on the page", len(r["boxes"]) == 2 and r["pages"] == 4
          and all(0 <= b["left"] and b["left"] + b["width"] <= 100 and 0 <= b["top"] <= 100 for b in r["boxes"]))
    check("text that isn't there gives no box", web.post("/api/find", json={**seams, "text": "Free coffee"}).json()["boxes"] == [])
    check("the page is a picture", web.get(f"/api/documents/{GARMENT}/pages/2").content.startswith(b"\x89PNG"))
    check("a page or file that doesn't exist", web.get(f"/api/documents/{GARMENT}/pages/9").status_code == 404
          and web.get("/api/documents/..%2f..%2fREADME.md/pages/1").status_code == 404)

    # ---------- documents ----------
    text = "9.1 Zebra buttons: A cracked zebra button is a major defect. " * 3
    r = web.put("/api/documents?name=Zebra%20rules.pdf", content=small_pdf(text))
    check("a PDF can be added", r.status_code == 201 and r.json()["source"] == "Zebra rules.pdf")
    mine = next(x for x in web.get("/api/documents").json() if x["mine"])
    check("it is in the list", mine["name"] == "Zebra rules.pdf" and mine["pages"] == 1)
    check("a file that isn't a PDF gives a message", "can't be read" in web.put("/api/documents?name=a.pdf", content=b"hello").json()["error"])
    old, server.MAX_MB = server.MAX_MB, 0.00001
    check("a file that is too big stops early", web.put("/api/documents?name=b.pdf", content=b"x" * 5000).status_code == 413)
    server.MAX_MB = old
    check("a sample can't be removed", web.request("DELETE", f"/api/documents/{GARMENT}").status_code == 400)
    check("your own can", web.request("DELETE", "/api/documents/Zebra%20rules.pdf").json() == {"removed": True}
          and not any(x["mine"] for x in web.get("/api/documents").json()))
    check("adding works again afterwards", not page_view.PDFIUM.locked())

    # ---------- questions ----------
    r = web.post("/api/ask", json={"question": "A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?", "previous": None, "source": None}).json()
    check("a calculation needs no model", r["record"]["result"] == "FAIL" and r["word"] == "FAIL" and "minor" in r["why"])
    check("it shows the right line of the guide", r["show"]["page"] == 2 and r["show"]["text"].startswith("Lot size 1,201 to 3,200")
          and len(web.post("/api/find", json=r["show"]).json()["boxes"]) == 2)
    before = {"question": r["understood"], "answer": r["content"], "last_verdict": r["understood"]}
    r2 = web.post("/api/ask", json={"question": "and with 9 minor?", "previous": before}).json()
    check("a follow-up keeps the other numbers", r2["record"]["result"] == "PASS" and "6 major" in r2["understood"])
    r3 = web.post("/api/ask", json={"question": "A lot of 2,000 had 6 major defects. Does it pass?"}).json()
    check("counts that weren't given aren't a pass", r3["word"] == "NOT FINAL")
    r4 = web.post("/api/ask", json={"question": "A lot of 600 had 0 critical, 1 major and 1 minor defects at level III. Does it pass?"}).json()
    check("a general table has a warning and no page", r4["record"]["warnings"] and r4["show"] is None)
    check("an empty question", web.post("/api/ask", json={"question": " "}).status_code == 400)
    check("a broken conversation", web.post("/api/ask", json={"question": "Hi", "previous": {"question": 4}}).status_code == 400)

    import generate
    rule_question = {"question": "Is a seam broken if it is shorter than 1 cm?"}
    generate.call_llm = lambda messages: "No, it is not broken [1]."
    r = web.post("/api/ask", json=rule_question).json()
    check("the rule comes with the answer", r["closest"]["text"].startswith("3.1 Open seams") and r["show"] == r["closest"] and r["rule"] == r["closest"])
    generate.call_llm = lambda messages: "I couldn't find this in the documents."
    r = web.post("/api/ask", json=rule_question).json()
    check("not found shows no page and no sources", "Not found" in r["shown"] and "show" not in r and r["sources"] == [])

    def gone(messages):
        raise ConnectionError
    generate.call_llm = gone
    r = web.post("/api/ask", json=rule_question).json()
    check("without Ollama there is a clear message", r["mode"] == "error" and "Ollama" in r["content"])

    def missing(messages):
        raise ollama.ResponseError("no model", 404)
    generate.call_llm = missing
    check("a missing model says what to run", "ollama pull" in web.post("/api/ask", json=rule_question).json()["content"])

    # ---------- feedback and saving ----------
    body = {"rating": "down", "question": "q", "understood": "q", "answer": "a", "sources": ["x p.1"], "settings": {"model": "m"}}
    web.post("/api/feedback", json=body)
    saved = json.loads(server.FEEDBACK_FILE.read_text(encoding="utf-8"))
    check("a wrong answer is saved", saved["rating"] == "down" and saved["sources"] == ["x p.1"])
    check("a rating that doesn't exist", web.post("/api/feedback", json={**body, "rating": "great"}).status_code == 400)
    text = web.post("/api/chat.md", json={"messages": [{"role": "user", "content": r2["question"]}, r2]}).text
    check("the chat can be saved", "and with 9 minor?" in text and "PASS" in text)
    check("a broken chat gives a message", web.post("/api/chat.md", json={"messages": [{"role": "assistant"}]}).status_code == 400)

print(f"\n{passed} of {passed + failed} tests passed")
sys.exit(bool(failed))
