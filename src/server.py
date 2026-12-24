"""The app: a small web server on this computer. The pages are in web/, the work is done by the other files here.

    browser  ->  /api/...  ->  inspections.py, agent.py, library.py, page_view.py  ->  JSON, PDF or PNG

Run it (from the project folder, environment active):
    python src/server.py

It only listens to this computer. There is no login, so don't open it to a network.
"""
import json
import re
import sys
import threading
import webbrowser
from datetime import date, datetime
from pathlib import Path

import ollama
import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import inspections
import page_view
from agent import agent_answer
from aql_table import AQLS, LEVEL_NAMES
from followup import complete
from generate import NOT_FOUND, OLLAMA_MODEL
from library import MAX_MB, MAX_SCANNED_PAGES, DocumentError, add_document, my_documents, remove_document
from report import answer_warnings, chat_markdown, file_name, inspection_pdf, sentence
from retrieve import TOP_K
from rules import every_rule, page_text
from sources import check_citations, source_list
from store import get_collection
from tools import AQL_SOURCE, ToolError, aql_sample_plan, aql_text

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
FEEDBACK_FILE = ROOT / "feedback" / "feedback.jsonl"
PORT = 8501
MAX_JSON = 5_000_000            # bytes; a long saved chat fits easily
MAX_QUESTION = 2000             # characters
reading = {"done": 0, "total": 0}                 # scanned pages read so far, for the progress text


class BadRequest(ValueError):
    pass


# ---------- one way in for every request ----------

def api(work, status: int = 200):
    """work(request, body) does the job in its own thread and returns data or a Response.
    Problems the user can fix become {"error": "..."}; the page shows that text."""
    async def endpoint(request: Request) -> Response:
        body = None
        if request.method != "GET":
            # Another website can't send this header here, so it can't change anything in the app
            if request.headers.get("x-qc-app") != "1":
                return JSONResponse({"error": "This request didn't come from the app."}, 403)
            limit = MAX_MB * 1_000_000 if request.method == "PUT" else MAX_JSON
            data = bytearray()
            try:
                async for part in request.stream():
                    data += part
                    if len(data) > limit:
                        return JSONResponse({"error": f"This is too big. The limit is {limit // 1_000_000} MB."}, 413)
            except ClientDisconnect:
                return Response(status_code=400)
            if request.method == "PUT":
                body = bytes(data)
            else:
                try:
                    body = json.loads(data or b"{}")
                except ValueError:
                    body = None
                if not isinstance(body, dict):
                    return JSONResponse({"error": "The request can't be read."}, 400)
        try:
            result = await run_in_threadpool(work, request, body)
        except (inspections.NotFound, page_view.PageError) as e:
            return JSONResponse({"error": str(e)}, 404)
        except (inspections.InspectionError, DocumentError, ToolError, BadRequest) as e:
            return JSONResponse({"error": str(e)}, 400)
        return result if isinstance(result, Response) else JSONResponse(result, status)
    return endpoint


def words(body: dict, key: str, limit: int, needed: bool = True) -> str:
    value = body.get(key) if body.get(key) is not None else ""
    if not isinstance(value, str) or (needed and not value.strip()):
        raise BadRequest(f"{key.capitalize()} is missing.")
    if len(value) > limit:
        raise BadRequest(f"{key.capitalize()} is too long. The limit is {limit:,} characters.")
    return value.strip()


# ---------- inspections ----------

def setup(request, body) -> dict:
    return {"levels": LEVEL_NAMES, "aqls": [{"value": a, "text": aql_text(a)} for a in AQLS], "max_mb": MAX_MB,
            "max_scanned": MAX_SCANNED_PAGES, "today": date.today().isoformat()}


def list_inspections(request, body) -> list:
    return inspections.every()


def create_inspection(request, body) -> dict:
    return inspections.create(body)


def one_inspection(request, body) -> dict:
    number = request.path_params["id"]
    if request.method == "PATCH":
        return inspections.update(number, body)
    if request.method == "DELETE":
        inspections.remove(number)
        return {"removed": True}
    return inspections.get(number)


def add_defect(request, body) -> dict:
    return inspections.add_defect(request.path_params["id"], body)


def one_defect(request, body) -> dict:
    number = request.path_params["id"]
    if request.method == "DELETE":
        return inspections.remove_defect(number)
    return inspections.count_defect(number, by=body.get("by"), to=body.get("to"))


def report_pdf(request, body) -> Response:
    report = inspections.report_of(request.path_params["id"])
    pdf, _ = inspection_pdf(report)                # characters it can't show are named in the PDF itself
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{file_name(report)}"'})


def sampling_plan(request, body) -> dict:
    q = request.query_params
    try:
        lot, aqls = int(q["lot_size"]), {"major": float(q["major_aql"]), "minor": float(q["minor_aql"])}
    except (KeyError, ValueError) as e:
        raise BadRequest("Lot size must be a whole number.") from e
    plan = aql_sample_plan(lot, q.get("level", "II"), aqls)
    return {"sample_size": plan["sample_size"], "from_guide": plan["from_guide"],
            **{name: {k: plan[name][k] for k in ("sample_size", "accept")} for name in inspections.LEVELS}}


def rules(request, body) -> list:
    return every_rule()


# ---------- documents ----------

def pages(name: str) -> int | None:
    try:
        return page_view.page_count(name)
    except page_view.PageError:                    # a damaged file must not hide the whole list
        return None


def documents(request, body) -> list:
    metadatas = get_collection().get(include=["metadatas"])["metadatas"]
    mine, here = my_documents(), page_view.files()
    found = []
    for name in sorted({m["source"] for m in metadatas}):
        found.append({"name": name, "mine": name in mine, "scanned": any(m.get("scanned") for m in metadatas if m["source"] == name),
                      "pages": pages(name) if name in here else None})
    return found


def add_pdf(request, body) -> dict:
    if not page_view.PDFIUM.acquire(blocking=False):
        raise BadRequest("Another document is being read. Try again when it is finished.")
    try:
        reading.update(done=0, total=0)
        return add_document(request.query_params.get("name", ""), body, lambda done, total: reading.update(done=done, total=total))
    finally:
        reading.update(done=0, total=0)
        page_view.PDFIUM.release()


def remove_pdf(request, body) -> dict:
    name = request.path_params["name"]
    if name not in my_documents():
        raise BadRequest("Only documents you added can be removed.")
    remove_document(name)
    return {"removed": True}


def page_png(request, body) -> Response:
    return Response(page_view.page_image(request.path_params["name"], request.path_params["page"]), media_type="image/png")


def find_on_page(request, body) -> dict:
    page = body.get("page")
    if not isinstance(page, int):
        raise BadRequest("Page is missing.")
    source = words(body, "source", 300)
    return {"pages": page_view.page_count(source), "boxes": page_view.find_text(source, page, words(body, "text", 5000, needed=False))}


# ---------- questions ----------

def limits_line(record: dict) -> dict | None:
    """The line of the company's AQL guide that a calculation used, so the page can mark it."""
    lots = re.search(r"lots of ([\d,]+ to [\d,]+ units)", record["source"])
    if not record["source"].startswith(AQL_SOURCE["source"]) or not lots:
        return None
    text = " ".join(page_text(**AQL_SOURCE).split())
    line = re.search(rf"Lot size {re.escape(lots[1])}: .*?reject \d+\..*?reject \d+\.", text)
    return {**AQL_SOURCE, "text": line[0] if line else ""}


def answer_question(question: str, previous: dict | None, source: str | None) -> dict:
    """An answer, or a message the user can act on when the local model isn't available."""
    try:
        full = complete(question, previous)
        return {**agent_answer(full, top_k=TOP_K, source=source), "understood": full}
    except ConnectionError:
        problem = "The assistant isn't running. Open the Ollama app, then ask again."
    except ollama.ResponseError as e:
        problem = (f"The model {OLLAMA_MODEL} isn't installed. Run \"ollama pull {OLLAMA_MODEL}\", then ask again."
                   if e.status_code == 404 else f"The local model reported a problem: {e.error}")
    return {"answer": problem, "chunks": [], "answered": False, "mode": "error", "understood": question}


def ask(request, body) -> dict:
    question, source = words(body, "question", MAX_QUESTION), words(body, "source", 300, needed=False) or None
    previous = body.get("previous")
    if previous is not None and not (isinstance(previous, dict) and isinstance(previous.get("question"), str)
                                     and isinstance(previous.get("answer"), str)
                                     and isinstance(previous.get("last_verdict"), (str, type(None)))):
        raise BadRequest("The conversation can't be read. Clear it and ask again.")
    result = answer_question(question, previous, source)
    answered, record = result["answered"], result.get("record")
    message = {
        "role": "assistant", "content": result["answer"], "question": question, "understood": result["understood"],
        "record": record, "mode": result.get("mode", "documents"), "rule": result.get("rule"),
        "sources": source_list(result["chunks"]) if answered else [],
        "checks": check_citations(result["answer"], result["chunks"]) if answered else [],
        "settings": {"top_k": TOP_K, "filter": source or "All documents", "model": OLLAMA_MODEL, "agent": True},
    }
    message["warnings"] = [] if record else answer_warnings(message)
    if message["sources"] and not message["checks"] and not record:
        message["warnings"].append("This answer doesn't name a page. Read the document before you use it.")
    if message["content"].strip() == NOT_FOUND:
        message["shown"] = "Not found in your documents. Try other words, or check that the right document has been added."
    if record:
        message["word"], message["why"] = sentence(record)
        message["show"] = limits_line(record)
    elif rule := result.get("closest"):
        message["show"] = message["closest"] = rule
    elif message["sources"]:
        cited = next((c for c in message["checks"] if c["status"] == "ok"), message["sources"][0])
        message["show"] = {"source": cited["source"], "page": cited["page"], "text": ""}
    return message


def feedback(request, body) -> dict:
    """Wrong answers become new test questions (eval/). Kept on this computer."""
    if body.get("rating") not in ("up", "down"):
        raise BadRequest("Rating is missing.")
    sources = body.get("sources") if isinstance(body.get("sources"), list) else []
    record = {"time": datetime.now().isoformat(timespec="seconds"), "rating": body["rating"],
              **{key: words(body, key, 20_000) for key in ("question", "understood", "answer")},
              "sources": [str(s)[:300] for s in sources[:20]],
              "settings": body.get("settings") if isinstance(body.get("settings"), dict) else {}}
    FEEDBACK_FILE.parent.mkdir(exist_ok=True)
    with FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"saved": True}


def saved_chat(request, body) -> Response:
    try:
        text = chat_markdown(body["messages"], date.today())
    except (KeyError, TypeError, AttributeError) as e:
        raise BadRequest("The conversation can't be read.") from e
    return Response(text, media_type="text/markdown")


# ---------- the server ----------

class SafeHeaders:
    """Nothing from outside may run or load in the page, and no other website may show it in a frame."""
    HEADERS = [(b"content-security-policy", b"default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                b"form-action 'none'; frame-ancestors 'none'"),
               (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"), (b"cache-control", b"no-cache")]

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def with_headers(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *self.HEADERS]
            await send(message)
        await self.app(scope, receive, with_headers if scope["type"] == "http" else send)


app = Starlette(
    routes=[
        Route("/api/setup", api(setup)),
        Route("/api/plan", api(sampling_plan)),
        Route("/api/rules", api(rules)),
        Route("/api/inspections", api(list_inspections), methods=["GET"]),
        Route("/api/inspections", api(create_inspection, 201), methods=["POST"]),
        Route("/api/inspections/{id:int}", api(one_inspection), methods=["GET", "PATCH", "DELETE"]),
        Route("/api/inspections/{id:int}/defects", api(add_defect, 201), methods=["POST"]),
        Route("/api/inspections/{id:int}/report.pdf", api(report_pdf)),
        Route("/api/defects/{id:int}", api(one_defect), methods=["PATCH", "DELETE"]),
        Route("/api/documents", api(documents), methods=["GET"]),
        Route("/api/documents", api(add_pdf, 201), methods=["PUT"]),
        Route("/api/documents/reading", api(lambda request, body: dict(reading))),
        Route("/api/documents/{name}", api(remove_pdf), methods=["DELETE"]),
        Route("/api/documents/{name}/pages/{page:int}", api(page_png)),
        Route("/api/find", api(find_on_page), methods=["POST"]),
        Route("/api/ask", api(ask), methods=["POST"]),
        Route("/api/feedback", api(feedback), methods=["POST"]),
        Route("/api/chat.md", api(saved_chat), methods=["POST"]),
        Mount("/", StaticFiles(directory=WEB, html=True)),
    ],
    # The host check stops another website from reaching the app through a name that points to this computer
    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]), Middleware(SafeHeaders)],
)


if __name__ == "__main__":
    from embedder import get_model
    threading.Thread(target=get_model, daemon=True).start()        # so the first question doesn't wait for it
    if "--no-browser" not in sys.argv:
        threading.Timer(2, webbrowser.open, [f"http://127.0.0.1:{PORT}"]).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
