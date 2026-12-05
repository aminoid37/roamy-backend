"""document -> extract -> clean -> chunk -> embeddings -> vector_store"""
from pathlib import Path


def chunk_markdown(text: str) -> list[str]:
    parts = [p.strip() for p in text.split("\n\n")]
    return [p for p in parts if len(p) > 20]


def load_folder(folder: Path) -> list[tuple[str, str]]:
    chunks = []
    for f in sorted(folder.glob("*.md")):
        for c in chunk_markdown(f.read_text(encoding="utf-8")):
            chunks.append((c, f.name))
    return chunks
