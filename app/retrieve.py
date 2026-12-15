"""Hybrid retrieval: BM25 (keywords) + dense vectors, merged with RRF.

Why both: lawyers search with exact tokens - "Section 73", "Order XXXIX",
case names, defined terms. Embeddings are bad at those. Embeddings are good
when the question is phrased differently from the text ("can I get my deposit
back if the builder is late?"). RRF lets us combine the two ranked lists
without having to calibrate BM25 scores against cosine scores.
"""
from app.store import db

RRF_K = 60  # the constant from the original RRF paper; rarely worth tuning


def rrf(rankings, k=RRF_K):
    scores = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=scores.get, reverse=True), scores


def retrieve(rag, query, top_k=6, court=None, year=None, mode="hybrid"):
    pool = max(top_k * 4, 20)  # over-fetch so filters don't leave us empty

    kw_ids = db.keyword_search(rag.conn, query, pool) if mode in ("hybrid", "keyword") else []

    vec_ids = []
    if mode in ("hybrid", "vector"):
        rows = rag.vectors.search(rag.embedder.embed_query(query), pool)
        vec_ids = db.chunk_ids_by_vec_rows(rag.conn, rows)

    order, scores = rrf([r for r in (kw_ids, vec_ids) if r])
    chunks = db.get_chunks(rag.conn, order)

    results = []
    for cid in order:
        c = chunks.get(cid)
        if not c:
            continue
        if court and (c["court"] or "").lower() != court.lower():
            continue
        if year and str(c["year"] or "") != str(year):
            continue
        c["score"] = round(scores[cid], 4)
        c["via"] = "+".join(n for n, ids in (("bm25", kw_ids), ("vector", vec_ids)) if cid in ids)
        results.append(c)
        if len(results) >= top_k:
            break
    return results
