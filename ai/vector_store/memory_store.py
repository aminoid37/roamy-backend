from ai.vector_store.base import VectorStore


class MemoryVectorStore(VectorStore):
    """In-memory store for development. Swap for pgvector / Chroma / FAISS / Pinecone later."""

    def __init__(self):
        self.items: list[tuple[list[float], str, dict]] = []

    def add(self, text, vector, metadata=None):
        self.items.append((vector, text, metadata or {}))

    def search(self, vector, k=3):
        scored = [(sum(a * b for a, b in zip(vector, v)), t, m) for v, t, m in self.items]
        scored.sort(key=lambda r: r[0], reverse=True)
        return scored[:k]
