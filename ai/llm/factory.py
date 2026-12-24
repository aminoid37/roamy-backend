from app.config.settings import get_settings
from ai.llm.base import LLMClient
from ai.llm.mock_client import MockLLM


def get_llm() -> LLMClient:
    provider = get_settings().llm_provider.lower()
    if provider == "mock":
        return MockLLM()
    # Add real providers here, e.g. ai/llm/gemini_client.py implementing LLMClient.
    raise ValueError(f"LLM provider '{provider}' is not implemented yet. Add a client in backend/ai/llm/.")
