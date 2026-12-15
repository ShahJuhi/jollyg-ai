from app.ingest.chunker import chunk_text
from app.ingest.clean import clean_text
from app.ingest.loaders import load_file
from app.store import db


def ingest_text(rag, text, meta):
    """Clean -> dedupe -> chunk -> embed -> store. Returns (doc_id, n_chunks, skipped)."""
    text = clean_text(text)
    if len(text) < 50:
        raise ValueError("document is empty after cleaning (scanned PDF?)")

    digest = db.sha1(text)
    existing = db.find_doc_by_hash(rag.conn, digest)
    if existing:
        return existing, 0, True

    chunks = chunk_text(text, rag.settings.chunk_tokens, rag.settings.chunk_overlap,
                        doc_type=meta.get("doc_type") or "judgment")

    # Put the title in front of each chunk before embedding. A chunk that just
    # says "the appellant's claim is barred" is useless without knowing which case.
    title = meta.get("title", "")
    vecs = rag.embedder.embed_docs([f"{title}\n{c.label}\n{c.text}" for c in chunks])

    rows = rag.vectors.add(vecs)
    with rag.conn:
        doc_id = db.insert_document(rag.conn, digest, meta)
        for chunk, row in zip(chunks, rows):
            db.insert_chunk(rag.conn, doc_id, chunk, row)
    rag.vectors.save()
    return doc_id, len(chunks), False


def ingest_file(rag, path, extra_meta=None):
    text, meta = load_file(path)
    if extra_meta:
        meta.update({k: v for k, v in extra_meta.items() if v})
    return ingest_text(rag, text, meta)
