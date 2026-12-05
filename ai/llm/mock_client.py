from ai.llm.base import LLMClient


class MockLLM(LLMClient):
    """Offline provider so the whole app runs without API keys."""

    def generate(self, system: str, messages: list[dict], context: str = "") -> str:
        if context:
            return context.strip().split("\n")[0][:400]
        return "I can help you find the perfect holiday. Tell me where you want to go, your budget and how many days."
