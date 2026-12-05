from pathlib import Path

from ai.embeddings.embedder import HashEmbedder
from ai.llm.factory import get_llm
from ai.rag.ingestion import load_folder
from ai.vector_store.memory_store import MemoryVectorStore

KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"


class RagService:
    def __init__(self):
        self.embedder = HashEmbedder()
        self.store = MemoryVectorStore()
        self.llm = get_llm()
        self.loaded = 0

    def ingest(self) -> int:
        for text, source in load_folder(KNOWLEDGE_DIR):
            self.store.add(text, self.embedder.embed(text), {"source": source})
            self.loaded += 1
        return self.loaded

    def retrieve(self, question: str, k: int = 2, min_score: float = 0.15):
        hits = self.store.search(self.embedder.embed(question), k)
        return [(s, t, m) for s, t, m in hits if s >= min_score]

    def answer(self, question: str) -> dict:
        hits = self.retrieve(question)
        if not hits:
            return {"answer": None, "sources": []}
        context = "\n".join(t for _, t, _ in hits)
        reply = self.llm.generate("Answer using only the context.", [{"role": "user", "content": question}], context)
        return {"answer": reply, "sources": [m.get("source") for _, _, m in hits]}


_rag: RagService | None = None


def get_rag() -> RagService:
    global _rag
    if _rag is None:
        _rag = RagService()
        _rag.ingest()
    return _rag
