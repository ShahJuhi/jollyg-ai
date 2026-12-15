from app.embed import make_embedder
from app.store import db
from app.store.vectors import VectorIndex


class Rag:
    """Holds the long-lived stuff: db connection, embedder, vector matrix."""

    def __init__(self, settings):
        self.settings = settings
        self.conn = db.connect(settings.db_path)
        self.embedder = make_embedder(settings)
        self.vectors = VectorIndex(settings.vectors_path, self.embedder.dim)

    def close(self):
        self.conn.close()
