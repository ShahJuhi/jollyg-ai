import re
import shutil
import time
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


def cite_links(text):
    # escape first, then turn [3] into a link to source #3 on the page
    safe = str(escape(text))
    safe = re.sub(r"\[(\d+)\]", r'<a class="cite" href="#src-\1">[\1]</a>', safe)
    return Markup(safe.replace("\n", "<br>"))


templates.env.filters["cite_links"] = cite_links


def run_query(rag, question, court=None, year=None, mode="hybrid", top_k=None):
    t0 = time.perf_counter()
    passages = retrieve(rag, question, top_k or settings.top_k, court or None, year or None, mode)
    t1 = time.perf_counter()
    result = answer(settings, question, passages)
    t2 = time.perf_counter()
    result["sources"] = passages
    result["timing_ms"] = {"retrieve": round((t1 - t0) * 1000), "generate": round((t2 - t1) * 1000)}
    return result


# ---- html pages ----

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    stats = db.stats(request.app.state.rag.conn)
    return templates.TemplateResponse(request, "index.html", {"stats": stats, "form": {}})


@app.post("/ask", response_class=HTMLResponse)
def ask_form(
    request: Request,
    question: str = Form(...),
    court: str = Form(""),
    year: str = Form(""),
    mode: str = Form("hybrid"),
):
    rag = request.app.state.rag
    form = {"question": question, "court": court, "year": year, "mode": mode}
    if len(question.strip()) < 3:
        return templates.TemplateResponse(
            request, "index.html",
            {"stats": db.stats(rag.conn), "form": form, "error": "Please type a real question."},
        )
    result = run_query(rag, question.strip(), court.strip(), year.strip(), mode)
    return templates.TemplateResponse(
        request, "index.html", {"stats": db.stats(rag.conn), "form": form, "result": result}
    )


@app.get("/documents", response_class=HTMLResponse)
def documents(request: Request, msg: str = ""):
    docs = db.list_documents(request.app.state.rag.conn)
    return templates.TemplateResponse(request, "documents.html", {"docs": docs, "msg": msg})


@app.post("/upload")
def upload(
    request: Request,
    file: UploadFile = File(...),
    court: str = Form(""),
    year: str = Form(""),
    doc_type: str = Form("judgment"),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(400, f"Unsupported file type {ext!r}. Use one of {sorted(SUPPORTED)}")

    # one folder per upload so the original file name survives (the loader uses it,
    # e.g. nia.json -> "Negotiable Instruments Act, 1881"). .name strips any path tricks.
    upload_dir = settings.data_dir / "uploads" / str(time.time_ns())
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / Path(file.filename).name
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    if dest.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024:
        dest.unlink()
        raise HTTPException(413, f"File bigger than {MAX_UPLOAD_MB} MB")

    try:
        _, n, skipped = ingest_file(
            request.app.state.rag, dest,
            {"court": court, "year": year, "doc_type": doc_type},
        )
    except ValueError as e:
        raise HTTPException(422, str(e))

    msg = "Already indexed, skipped." if skipped else f"Indexed {file.filename}: {n} chunks."
    return RedirectResponse(f"/documents?msg={msg}", status_code=303)


# ---- json api (same pipeline, for scripts / a future frontend) ----

class AskIn(BaseModel):
    question: str = Field(min_length=3)
    court: str | None = None
    year: str | None = None
    mode: str = Field("hybrid", pattern="^(hybrid|keyword|vector)$")
    top_k: int = Field(6, ge=1, le=20)


@app.post("/api/ask")
def api_ask(body: AskIn, request: Request):
    return run_query(request.app.state.rag, body.question, body.court, body.year, body.mode, body.top_k)


@app.get("/health")
def health(request: Request):
    return {"ok": True, **db.stats(request.app.state.rag.conn), "llm": bool(settings.llm_base_url)}
