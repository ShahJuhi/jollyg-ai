"""Brute-force vector index: a numpy matrix of normalised embeddings.

A dot product over 100k x 384 floats is a few ms. FAISS / pgvector / qdrant only
start paying off well past that, and they hide what's going on - which defeats
the point of a learning project. Swap this class out later, the interface is tiny.
"""
import threading

import numpy as np


class VectorIndex:
    def __init__(self, path, dim):
        self.path = path
        self.dim = dim
        self._lock = threading.Lock()
        if path.exists():
            self.matrix = np.load(path)
            if self.matrix.shape[1] != dim:
                raise RuntimeError(
                    f"{path} has dim {self.matrix.shape[1]} but embedder gives {dim}. "
                    "You changed EMBED_BACKEND/EMBED_MODEL - delete var/ and re-ingest."
                )
        else:
            self.matrix = np.zeros((0, dim), dtype=np.float32)

    def __len__(self):
        return self.matrix.shape[0]

    def add(self, vecs):
        """Append rows, return the row numbers they got."""
        with self._lock:
            start = len(self)
            self.matrix = np.vstack([self.matrix, vecs.astype(np.float32)])
            return list(range(start, len(self)))

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            np.save(self.path, self.matrix)

    def search(self, qvec, k=20):
        if len(self) == 0:
            return []
        scores = self.matrix @ qvec.astype(np.float32)
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [int(i) for i in top]
