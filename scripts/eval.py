"""Retrieval eval: hit@k and MRR on a small hand-written question set.

Measure retrieval separately from generation. If the right passage isn't in the
top-k, no prompt engineering will save the answer.

    python -m scripts.eval
    python -m scripts.eval --k 3 --modes keyword vector hybrid
"""
import argparse
import json
import re
from pathlib import Path

from app.config import settings
from app.rag import Rag
from app.retrieve import retrieve


def is_hit(passage, case):
    if case["expect_title"].lower() not in (passage["title"] or "").lower():
        return False
    label = case.get("expect_label")
    if label is None:
        return True
    # "Section 14" must not match "Section 141" or "Section 14A"
    return re.search(rf"\b{re.escape(label)}(?![0-9A-Z])", passage["label"]) is not None


def run(rag, cases, mode, k):
    hits, rr = 0, 0.0
    misses = []
    for case in cases:
        results = retrieve(rag, case["q"], top_k=k, mode=mode)
        rank = next((i for i, p in enumerate(results, 1) if is_hit(p, case)), None)
        if rank:
            hits += 1
            rr += 1 / rank
        else:
            misses.append(case["q"])
    n = len(cases)
    return hits / n, rr / n, misses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="eval/questions.jsonl")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--modes", nargs="+", default=["keyword", "vector", "hybrid"])
    args = ap.parse_args()

    cases = [json.loads(l) for l in Path(args.file).read_text().splitlines() if l.strip()]
    rag = Rag(settings)
    print(f"{len(cases)} questions, k={args.k}, embedder={settings.embed_backend}\n")
    print(f"{'mode':<8} {'hit@k':>6} {'MRR':>6}")
    for mode in args.modes:
        hit, mrr, misses = run(rag, cases, mode, args.k)
        print(f"{mode:<8} {hit:>6.2f} {mrr:>6.2f}")
        for q in misses:
            print(f"    miss: {q}")


if __name__ == "__main__":
    main()
