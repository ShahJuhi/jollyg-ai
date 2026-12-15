"""Turn files on disk into (text, metadata) pairs.

Three real-world shapes:
  * bare act JSON (civictech-India): list of sections, keys differ per file
  * Supreme Court PDF + its .meta.json sidecar written by scripts/fetch_sc_india.py
  * any other PDF/TXT someone uploads through the form
"""
import json
import re
from pathlib import Path

from pypdf import PdfReader

SUPPORTED = {".pdf", ".txt", ".md", ".json"}

# Display names for acts we know. Unknown files fall back to the file name.
ACT_NAMES = {
    "nia": "Negotiable Instruments Act, 1881",
    "cpc": "Code of Civil Procedure, 1908",
}


def load_file(path):
    path = Path(path)
    ext = path.suffix.lower()

    if path.name.endswith(".meta.json"):
        raise ValueError("sidecar metadata file, not a document")

    if ext == ".json":
        text, meta = load_act_json(path)
    elif ext == ".pdf":
        text, meta = read_pdf(path), read_sidecar(path)
    elif ext in (".txt", ".md"):
        text, meta = path.read_text(encoding="utf-8", errors="ignore"), {}
    else:
        raise ValueError(f"don't know how to read {ext} files")

    meta.setdefault("title", path.stem.replace("_", " "))
    meta.setdefault("source", str(path))
    return text, meta


def read_pdf(path):
    reader = PdfReader(str(path))
    joined = "\n\n".join((page.extract_text() or "") for page in reader.pages)
    # Older judgments are often scans. pypdf gives back nothing; we need OCR for those.
    if len(joined.strip()) < 200:
        print(f"WARNING: {path.name} has almost no text, probably scanned (needs OCR)")
    return joined


def read_sidecar(pdf_path):
    side = pdf_path.with_name(pdf_path.stem + ".meta.json")
    if not side.exists():
        return {}
    raw = json.loads(side.read_text(encoding="utf-8"))
    meta = {k: v for k, v in raw.items() if v not in (None, "", "nan")}
    if meta.get("title"):
        # dataset titles are "PETITIONER vs RESPONDENT" in caps; keep as is, just trim
        meta["title"] = " ".join(meta["title"].split())
    return meta


# --- bare acts -------------------------------------------------------------

# India Code marks amended text with footnote numbers: "1[(3) It extends...",
# "2* * * * *", and sometimes glued to words: "thirty1 days". They're noise for search
# and make the model quote "thirty1".
AMENDMENT_MARK = re.compile(r"(?<![\w(])\d{1,2}(?=\[|\*)")
GLUED_FOOTNOTE = re.compile(r"(?<=[a-z]{3})\d{1,2}\b")


def clean_act_text(s):
    s = AMENDMENT_MARK.sub("", s)
    s = GLUED_FOOTNOTE.sub("", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def _section_fields(row):
    # nia.json: section, section_title, section_desc  |  cpc.json: section, title, description
    num = row.get("section") or row.get("Section")
    title = row.get("section_title") or row.get("title") or ""
    body = row.get("section_desc") or row.get("description") or ""
    return num, title, body


def load_act_json(path):
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ValueError(f"{path.name}: expected a list of section objects")

    parts = []
    for row in rows:
        num, title, body = _section_fields(row)
        if num in (None, "") or not str(body).strip():
            continue
        # Write it the way the chunker expects: "Section 138. Title.\nbody"
        title = str(title).strip().rstrip(".")
        parts.append(f"Section {num}. {title}.\n{clean_act_text(str(body))}")

    if not parts:
        raise ValueError(f"{path.name}: no usable sections (schema not recognised?)")

    name = ACT_NAMES.get(path.stem.lower(), path.stem)
    year = re.search(r"(1[89]\d\d|20\d\d)", name)
    meta = {"title": name, "doc_type": "statute", "court": "Parliament of India",
            "year": year.group(1) if year else None}
    return "\n\n".join(parts), {k: v for k, v in meta.items() if v}
