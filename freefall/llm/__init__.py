"""
LLM provider package for Windows Freefall.
"""

from freefall.llm.base import (
    LLMProvider,
    Message,
    CompletionResult,
    ToolCall,
    MessageRole,
    SCREEN_TOOLS,
)
from freefall.llm.anthropic import AnthropicProvider, create_anthropic_provider
from freefall.llm.openai import OpenAIProvider, OpenRouterProvider, create_openai_provider, create_openrouter_provider
from freefall.llm.google import GoogleProvider, create_google_provider
from freefall.llm.ollama import OllamaProvider, create_ollama_provider

# Provider registry
PROVIDER_FACTORIES = {
    "anthropic": create_anthropic_provider,
    "openai": create_openai_provider,
    "google": create_google_provider,
    "ollama": create_ollama_provider,
    "openrouter": create_openrouter_provider,
}


def create_provider(name: str, config) -> LLMProvider:
    """Create an LLM provider by name."""
    factory = PROVIDER_FACTORIES.get(name.lower())
    if not factory:
        raise ValueError(f"Unknown LLM provider: {name}")
    return factory(config)


def get_available_providers(config) -> dict[str, LLMProvider]:
    """Get all available (configured) providers."""
    providers = {}
    for name, factory in PROVIDER_FACTORIES.items():
        try:
            provider = factory(config.llm.get(name))
            if provider.is_available():
                providers[name] = provider
        except Exception:
            pass
    return providers


__all__ = [
    "LLMProvider",
    "Message",
    "CompletionResult",
    "ToolCall",
    "MessageRole",
    "SCREEN_TOOLS",
    "AnthropicProvider",
    "OpenAIProvider",
    "OpenRouterProvider",
    "GoogleProvider",
    "OllamaProvider",
    "create_anthropic_provider",
    "create_openai_provider",
    "create_openrouter_provider",
    "create_google_provider",
    "create_ollama_provider",
    "create_provider",
    "get_available_providers",
    "PROVIDER_FACTORIES",
]