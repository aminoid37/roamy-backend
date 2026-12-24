from abc import ABC, abstractmethod


class LLMClient(ABC):
    """Every LLM provider (Gemini, OpenAI, Ollama...) implements this one method."""

    @abstractmethod
    def generate(self, system: str, messages: list[dict], context: str = "") -> str:
        ...
