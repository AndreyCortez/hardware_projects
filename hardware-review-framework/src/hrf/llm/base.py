"""Abstract LLM interface for provider-agnostic usage."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMConfig:
    """Configuration for an LLM provider."""

    provider: str = "deepseek"
    api_key: str = ""
    model: str = ""
    base_url: str = ""
    temperature: float = 0.3
    max_tokens: int = 4096

    @property
    def resolved_model(self) -> str:
        """Get the model name, using provider default if not set."""
        if self.model:
            return self.model
        defaults = {
            "deepseek": "deepseek-chat",
            "openai": "gpt-4o",
            "anthropic": "claude-sonnet-4-20250514",
            "openrouter": "anthropic/claude-sonnet-4",
            "groq": "llama-3.3-70b-versatile",
            "xai": "grok-2-1212",
        }
        return defaults.get(self.provider, "deepseek-chat")

    @property
    def resolved_base_url(self) -> str:
        """Get the base URL, using provider default if not set."""
        if self.base_url:
            return self.base_url
        defaults = {
            "deepseek": "https://api.deepseek.com",
            "openai": "https://api.openai.com/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "groq": "https://api.groq.com/openai/v1",
            "xai": "https://api.x.ai/v1",
        }
        return defaults.get(self.provider, "https://api.deepseek.com/v1")


@dataclass
class LLMMessage:
    role: str  # "system", "user", "assistant"
    content: str


class BaseLLM(ABC):
    """Abstract base class for LLM providers."""

    def __init__(self, config: LLMConfig):
        self.config = config

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Send messages to the LLM and return the response text."""
        ...

    @abstractmethod
    async def generate_with_system(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Convenience: system prompt + user prompt → response."""
        ...
