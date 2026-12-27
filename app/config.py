import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path=".env"):
    # tiny .env reader so we don't need python-dotenv for 10 lines of config
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip())


_load_dotenv()


@dataclass
class Settings:
    data_dir: Path = Path(os.getenv("JOLLYG_DATA_DIR", "var"))
    embed_backend: str = os.getenv("EMBED_BACKEND", "hash")
    embed_model: str = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    chunk_tokens: int = int(os.getenv("CHUNK_TOKENS", 200))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", 40))
    top_k: int = int(os.getenv("TOP_K", 6))
    # The hash embedder adds noise to hybrid search (eval: keyword 1.00 vs hybrid 0.90 hit@5),
    # so keyword is the default until a real embedder is switched on.
    retrieval_mode: str = os.getenv("RETRIEVAL_MODE") or (
        "keyword" if os.getenv("EMBED_BACKEND", "hash") == "hash" else "hybrid"
    )
    llm_base_url: str = os.getenv("LLM_BASE_URL", "")
    llm_model: str = os.getenv("LLM_MODEL", "")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")

    @property
    def db_path(self):
        return self.data_dir / "jollyg.db"

    @property
    def vectors_path(self):
        return self.data_dir / "vectors.npy"


settings = Settings()
