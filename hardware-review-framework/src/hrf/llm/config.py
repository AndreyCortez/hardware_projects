"""LLM configuration loading from config.yaml and environment."""

import os
from pathlib import Path
from typing import Optional

import yaml

from .base import LLMConfig


def load_llm_config(config_path: Optional[str | Path] = None) -> LLMConfig:
    """Load LLM configuration from config file, with env var overrides.

    Priority: env vars > config file > defaults
    """
    cfg = {}

    if config_path:
        path = Path(config_path)
        if path.exists():
            try:
                raw = yaml.safe_load(path.read_text()) or {}
                cfg = raw.get("llm", {})
            except Exception:
                pass

    # Default provider from env
    provider = (
        os.environ.get("HRF_LLM_PROVIDER")
        or cfg.get("provider")
        or "deepseek"
    )

    api_key = (
        os.environ.get("HRF_LLM_API_KEY")
        or cfg.get("api_key")
        or ""
    )

    model = (
        os.environ.get("HRF_LLM_MODEL")
        or cfg.get("model")
        or ""
    )

    base_url = (
        os.environ.get("HRF_LLM_BASE_URL")
        or cfg.get("base_url")
        or ""
    )

    return LLMConfig(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
    )


def get_llm(config_path: Optional[str | Path] = None):
    """Factory: load config, create the appropriate LLM instance."""
    from .openai_compat import OpenAICompatibleLLM

    llm_config = load_llm_config(config_path)
    return OpenAICompatibleLLM(llm_config)
