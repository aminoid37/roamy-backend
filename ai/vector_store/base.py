from abc import ABC, abstractmethod


class VectorStore(ABC):
    @abstractmethod
    def add(self, text: str, vector: list[float], metadata: dict | None = None) -> None: ...

    @abstractmethod
    def search(self, vector: list[float], k: int = 3) -> list[tuple[float, str, dict]]: ...
