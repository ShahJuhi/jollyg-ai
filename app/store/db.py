"""SQLite holds documents, chunks and the keyword index (FTS5 = BM25 for free).

Why sqlite and not postgres/elastic: one file, zero setup, and FTS5 ranks with
BM25 out of the box. Good enough for tens of thousands of judgments on a laptop.
"""
import hashlib
import json
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id        INTEGER PRIMARY KEY,
    sha1      TEXT UNIQUE NOT NULL,
    title     TEXT,
    source    TEXT,
    court     TEXT,
    year      TEXT,
    doc_type  TEXT,
    meta      TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
    id        INTEGER PRIMARY KEY,
    doc_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    position  INTEGER,
    label     TEXT,
    text      TEXT NOT NULL,
    vec_row   INTEGER   -- row in vectors.npy
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, chunk_id UNINDEXED, tokenize = 'porter unicode61'
);
"""


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def sha1(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def find_doc_by_hash(conn, digest):
    row = conn.execute("SELECT id FROM documents WHERE sha1 = ?", (digest,)).fetchone()
    return row["id"] if row else None


def insert_document(conn, digest, meta):
    known = ("title", "source", "court", "year", "doc_type")
    rest = {k: v for k, v in meta.items() if k not in known}
    cur = conn.execute(
        "INSERT INTO documents (sha1, title, source, court, year, doc_type, meta) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (digest, *(meta.get(k) for k in known), json.dumps(rest)),
    )
    return cur.lastrowid


def insert_chunk(conn, doc_id, chunk, vec_row):
    cur = conn.execute(
        "INSERT INTO chunks (doc_id, position, label, text, vec_row) VALUES (?, ?, ?, ?, ?)",
        (doc_id, chunk.position, chunk.label, chunk.text, vec_row),
    )
    conn.execute(
        "INSERT INTO chunks_fts (text, chunk_id) VALUES (?, ?)", (chunk.text, cur.lastrowid)
    )
    return cur.lastrowid


def _fts_query(q):
    # FTS5 has its own query syntax and blows up on things like "s.73" or quotes.
    # Strip to plain terms and OR them; BM25 still rewards docs matching more terms.
    terms = re.findall(r"[A-Za-z0-9]+", q)
    terms = [t for t in terms if len(t) > 1]
    return " OR ".join(f'"{t}"' for t in terms)


def keyword_search(conn, query, limit=20):
    fts = _fts_query(query)
    if not fts:
        return []
    rows = conn.execute(
        "SELECT chunk_id, bm25(chunks_fts) AS score FROM chunks_fts "
        "WHERE chunks_fts MATCH ? ORDER BY score LIMIT ?",
        (fts, limit),
    ).fetchall()
    # bm25() is "lower is better", we only need the order anyway
    return [int(r["chunk_id"]) for r in rows]


def get_chunks(conn, ids):
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT c.id, c.label, c.text, c.vec_row, d.id AS doc_id, d.title, d.court, "
        f"d.year, d.source FROM chunks c JOIN documents d ON d.id = c.doc_id "
        f"WHERE c.id IN ({marks})",
        ids,
    ).fetchall()
    return {r["id"]: dict(r) for r in rows}


def chunk_ids_by_vec_rows(conn, rows):
    if not rows:
        return []
    marks = ",".join("?" * len(rows))
    found = conn.execute(
        f"SELECT id, vec_row FROM chunks WHERE vec_row IN ({marks})", rows
    ).fetchall()
    by_row = {r["vec_row"]: r["id"] for r in found}
    return [by_row[r] for r in rows if r in by_row]


def list_documents(conn):
    return conn.execute(
        "SELECT d.id, d.title, d.court, d.year, d.doc_type, COUNT(c.id) AS n_chunks "
        "FROM documents d LEFT JOIN chunks c ON c.doc_id = d.id GROUP BY d.id ORDER BY d.id DESC"
    ).fetchall()


def stats(conn):
    docs = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    return {"documents": docs, "chunks": chunks}


def library_summary(conn):
    """What the assistant can search, for the opening screen."""
    acts = [r["title"] for r in conn.execute(
        "SELECT title FROM documents WHERE doc_type = 'statute' ORDER BY year, title")]
    judgments = conn.execute(
        "SELECT COUNT(*) FROM documents WHERE doc_type = 'judgment'").fetchone()[0]
    other = conn.execute(
        "SELECT COUNT(*) FROM documents WHERE doc_type NOT IN ('statute', 'judgment') "
        "OR doc_type IS NULL").fetchone()[0]
    return {"acts": acts, "judgments": judgments, "other": other}
