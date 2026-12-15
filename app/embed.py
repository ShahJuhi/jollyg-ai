import re
import zlib

import numpy as np

TOKEN = re.compile(r"[a-z0-9]+")


class HashEmbedder:
    """Feature-hashing bag of words + bigrams. No model download, deterministic,
    fine for wiring things up and for tests. It is NOT semantic: "termination"
    and "rescission" share nothing here. Use the "st" backend for real work."""

    def __init__(self, dim=1024):
        self.dim = dim

    def _vec(self, text):
        toks = TOKEN.findall(text.lower())
        feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
        v = np.zeros(self.dim, dtype=np.float32)
        for f in feats:
            h = zlib.crc32(f.encode())
            v[h % self.dim] += 1.0 if (h >> 31) & 1 else -1.0
        v = np.sign(v) * np.log1p(np.abs(v))
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_docs(self, texts):
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim))

    def embed_query(self, text):
        return self._vec(text)


class STEmbedder:
    def __init__(self, model_name):
        from sentence_transformers import SentenceTransformer  # heavy import, keep it lazy

        self.model = SentenceTransformer(model_name)
        self.dim = self.model.get_sentence_embedding_dimension()
        # bge models were trained with an instruction on the query side only
        self.query_prefix = (
            "Represent this sentence for searching relevant passages: "
            if "bge" in model_name.lower() else ""
        )

    def embed_docs(self, texts):
        return self.model.encode(texts, normalize_embeddings=True, batch_size=32)

    def embed_query(self, text):
        return self.model.encode(self.query_prefix + text, normalize_embeddings=True)


def make_embedder(settings):
    if settings.embed_backend == "st":
        return STEmbedder(settings.embed_model)
    return HashEmbedder()
