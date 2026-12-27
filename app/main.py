import re
import shutil
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from pydantic import BaseModel, Field

from app.config import settings
from app.generate import answer
from app.ingest.loaders import SUPPORTED
from app.ingest.pipeline import ingest_file
from app.rag import Rag
from app.retrieve import retrieve
from app.store import db

HERE = Path(__file__).parent
MAX_UPLOAD_MB = 25


@asynccontextmanager
async def lifespan(app):
    app.state.rag = Rag(settings)
    yield
    app.state.rag.close()


app = FastAPI(title="JollyG AI", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

def static_url(name):
    # The file's modified time goes in the URL, so after an edit the browser
    # fetches the new CSS/JS instead of reusing its cached copy.
    version = int((HERE / "static" / name).stat().st_mtime)
    return f"/static/{name}?v={version}"


templates.env.globals["static_url"] = static_url

def answer_html(text, ex_id):
    # Escape first, then add markup. The text comes from an LLM that read PDFs,
    # so it must never be trusted as HTML.
    safe = str(escape(text))
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)  # small models love **bold**
    safe = re.sub(
        r"\s*\[(\d+)\]",  # swallow the space before [n] so the number hugs the word
        rf'<sup><a class="cite" href="#{ex_id}-a\1" data-note="{ex_id}-a\1">\1</a></sup>',
        safe,
    )
    paras = [p.strip() for p in re.split(r"\n\s*\n", safe) if p.strip()]
    return Markup("".join(f"<p>{p.replace(chr(10), '<br>')}</p>" for p in paras))


def pinpoint(label):
    # how a lawyer writes it: "s. 138", "para 7", "paras 12–14"
    label = re.sub(r"^Section ", "s. ", label)
    label = re.sub(r" to Section ", "–", label)
    return re.sub(r"(\d)-(\d)", "\\1–\\2", label)


def case_name(title):
    # the SC dataset gives "THE PATNA MUNICIPAL CORPORATION & ORS. versus M/S TRIBRO AD BUREAU & ORS."
    title = re.sub(r"\s+(versus|vs\.?|v/s)\s+", " v. ", title or "", flags=re.I)
    if title.isupper() or sum(c.isupper() for c in title) > 0.6 * sum(c.isalpha() for c in title):
        small = {"of", "and", "the", "for", "in", "v."}
        def fix(w):
            if re.fullmatch(r"(?:[A-Z]\.){2,},?", w):  # U.P., M.P. stay as they are
                return w
            return w.lower() if w.lower() in small else w.capitalize()
        words = [fix(w) for w in title.split()]
        words[0] = words[0].capitalize()
        title = " ".join(words)
    return re.sub(r"^The ", "", title)


def court_short(court):
    return {"Supreme Court of India": "Supreme Court"}.get(court, court)


templates.env.filters.update(answer_html=answer_html, pinpoint=pinpoint,
                             case_name=case_name, court_short=court_short)


def run_query(rag, question, court=None, year=None, mode=None, top_k=None):
    t0 = time.perf_counter()
    passages = retrieve(rag, question, top_k or settings.top_k, court or None, year or None,
                        mode or settings.retrieval_mode)
    t1 = time.perf_counter()
    result = answer(settings, question, passages)
    t2 = time.perf_counter()
    result["sources"] = passages
    result["timing_ms"] = {"retrieve": round((t1 - t0) * 1000), "generate": round((t2 - t1) * 1000)}
    return result


def exchange(rag, question, court, year):
    # ex_id keeps citation anchors unique when several answers sit on one page
    return {
        "id": "q" + uuid.uuid4().hex[:8],
        "question": question,
        "court": court,
        "year": year,
        "result": run_query(rag, question, court, year),
    }


def page(request, **extra):
    library = db.library_summary(request.app.state.rag.conn)
    return templates.TemplateResponse(request, "index.html", {"library": library, **extra})


# ---- pages ----

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return page(request, exchanges=[])


@app.get("/ask")
def ask_get():
    # /ask opened from the address bar or history: the conversation lives on /
    return RedirectResponse("/", status_code=303)


@app.post("/ask", response_class=HTMLResponse)
def ask_page(request: Request, question: str = Form(""), court: str = Form(""), year: str = Form("")):
    # Without JavaScript the form posts here and gets a whole page back.
    question = question.strip()
    if len(question) < 3:
        return page(request, exchanges=[], error="Type a question first.")
    ex = exchange(request.app.state.rag, question, court.strip(), year.strip())
    return page(request, exchanges=[ex])


@app.post("/ask/fragment", response_class=HTMLResponse)
def ask_fragment(request: Request, question: str = Form(""), court: str = Form(""), year: str = Form("")):
    # With JavaScript only the new exchange is rendered and appended to the thread.
    question = question.strip()
    if len(question) < 3:
        raise HTTPException(422, "Type a question first.")
    ex = exchange(request.app.state.rag, question, court.strip(), year.strip())
    return templates.TemplateResponse(request, "_exchange.html", {"ex": ex})


@app.post("/documents")
def add_document(
    request: Request,
    file: UploadFile = File(...),
    doc_type: str = Form("judgment"),
    court: str = Form(""),
    year: str = Form(""),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(400, f"JollyG AI reads PDF, TXT, MD and JSON files, not {ext or 'this file type'}.")

    # one folder per upload so the original file name survives (the loader uses it,
    # e.g. nia.json -> "Negotiable Instruments Act, 1881"). .name strips any path tricks.
    upload_dir = settings.data_dir / "uploads" / str(time.time_ns())
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / Path(file.filename).name
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    if dest.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024:
        dest.unlink()
        raise HTTPException(413, f"That file is over {MAX_UPLOAD_MB} MB.")

    try:
        _, n, skipped = ingest_file(request.app.state.rag, dest,
                                    {"court": court, "year": year, "doc_type": doc_type})
    except ValueError as e:
        raise HTTPException(422, str(e))

    if skipped:
        return {"added": False, "message": f"{file.filename} is already in the library."}
    unit = "sections" if doc_type == "statute" else "passages"
    return {"added": True, "message": f"Added {file.filename} ({n} {unit}). You can ask about it now."}


# ---- json api (same pipeline, for scripts) ----

class AskIn(BaseModel):
    question: str = Field(min_length=3)
    court: str | None = None
    year: str | None = None
    mode: str | None = Field(None, pattern="^(hybrid|keyword|vector)$")
    top_k: int = Field(6, ge=1, le=20)


@app.post("/api/ask")
def api_ask(body: AskIn, request: Request):
    return run_query(request.app.state.rag, body.question, body.court, body.year, body.mode, body.top_k)


@app.get("/health")
def health(request: Request):
    return {"ok": True, **db.stats(request.app.state.rag.conn), "llm": bool(settings.llm_base_url)}
