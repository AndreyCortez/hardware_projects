"""OpenAI-compatible LLM provider (supports DeepSeek, OpenAI, Groq, etc.)."""

from typing import Optional

from openai import AsyncOpenAI

from .base import BaseLLM, LLMConfig, LLMMessage


class OpenAICompatibleLLM(BaseLLM):
    """LLM provider using OpenAI-compatible API.

    Works with: DeepSeek, OpenAI, OpenRouter, Groq, xAI, etc.
    """

    def __init__(self, config: LLMConfig):
        super().__init__(config)
        self._client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.resolved_base_url,
        )

    async def generate(
        self,
        messages: list[LLMMessage],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        openai_messages = [
            {"role": m.role, "content": m.content} for m in messages
        ]
        response = await self._client.chat.completions.create(
            model=self.config.resolved_model,
            messages=openai_messages,
            temperature=temperature or self.config.temperature,
            max_tokens=max_tokens or self.config.max_tokens,
        )
        return response.choices[0].message.content or ""

    async def generate_with_system(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        messages = [
            LLMMessage(role="system", content=system_prompt),
            LLMMessage(role="user", content=user_prompt),
        ]
        return await self.generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
