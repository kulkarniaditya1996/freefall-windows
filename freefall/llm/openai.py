"""
OpenAI LLM provider (also used for OpenRouter).
"""

import logging
from typing import List, Optional, AsyncIterator, Dict, Any

import openai
from freefall.config import LLMProviderConfig
from freefall.llm.base import (
    LLMProvider,
    Message,
    CompletionResult,
    ToolCall,
    MessageRole,
)
from freefall.utils.keys import get_llm_key
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class OpenAIProvider(LLMProvider):
    """OpenAI provider (GPT models)."""

    DEFAULT_MODELS = [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4-turbo",
        "gpt-4",
        "gpt-3.5-turbo",
    ]

    def __init__(self, config: LLMProviderConfig):
        self.config = config
        self._client: Optional[openai.AsyncOpenAI] = None
        self._model = config.model or "gpt-4o"

    @property
    def name(self) -> str:
        return "openai"

    @property
    def models(self) -> List[str]:
        return self.DEFAULT_MODELS

    @property
    def current_model(self) -> str:
        return self._model

    def set_model(self, model: str) -> bool:
        if model in self.DEFAULT_MODELS or model.startswith("gpt-"):
            self._model = model
            self.config.model = model
            return True
        return False

    def is_available(self) -> bool:
        """Check if API key is configured."""
        api_key = self.config.api_key or get_llm_key("openai")
        return api_key is not None

    def _get_client(self) -> openai.AsyncOpenAI:
        """Get or create OpenAI client."""
        if self._client is None:
            api_key = self.config.api_key or get_llm_key("openai")
            if not api_key:
                raise RuntimeError(
                    "OpenAI API key not configured. "
                    "Run: freefall config set-key openai <key>"
                )

            base_url = self.config.base_url
            self._client = openai.AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
            )
        return self._client

    def _convert_messages(self, messages: List[Message]) -> List[Dict[str, Any]]:
        """Convert our Message format to OpenAI format."""
        openai_messages = []

        for msg in messages:
            role = msg.role.value

            if msg.tool_calls:
                # Assistant message with tool calls
                openai_messages.append({
                    "role": role,
                    "content": msg.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": tc.arguments if isinstance(tc.arguments, str) else str(tc.arguments),
                            }
                        }
                        for tc in msg.tool_calls
                    ],
                })
            elif msg.role == MessageRole.TOOL:
                # Tool result
                openai_messages.append({
                    "role": "tool",
                    "content": msg.content,
                    "tool_call_id": msg.tool_call_id,
                })
            else:
                # Regular message
                openai_messages.append({
                    "role": role,
                    "content": msg.content,
                })

        return openai_messages

    def _convert_tools(self, tools: Optional[List[Dict]]) -> Optional[List[Dict]]:
        """Convert our tool format to OpenAI format."""
        if not tools:
            return None

        openai_tools = []
        for tool in tools:
            if tool.get("type") == "function":
                fn = tool["function"]
                openai_tools.append({
                    "type": "function",
                    "function": {
                        "name": fn["name"],
                        "description": fn.get("description", ""),
                        "parameters": fn.get("parameters", {"type": "object", "properties": {}}),
                    }
                })
        return openai_tools

    async def complete(
        self,
        messages: List[Message],
        tools: Optional[List[Dict]] = None,
        tool_choice: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> CompletionResult:
        """Generate a completion using OpenAI."""
        client = self._get_client()

        openai_messages = self._convert_messages(messages)
        openai_tools = self._convert_tools(tools)

        # Prepare tool choice
        openai_tool_choice = None
        if tool_choice:
            if tool_choice in ("auto", "none", "required"):
                openai_tool_choice = tool_choice
            else:
                openai_tool_choice = {"type": "function", "function": {"name": tool_choice}}

        # Call API
        response = await client.chat.completions.create(
            model=self._model,
            messages=openai_messages,
            tools=openai_tools,
            tool_choice=openai_tool_choice,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

        # Parse response
        choice = response.choices[0]
        content = choice.message.content or ""
        tool_calls = []

        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                import json
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=json.loads(tc.function.arguments) if isinstance(tc.function.arguments, str) else tc.function.arguments,
                ))

        return CompletionResult(
            content=content,
            tool_calls=tool_calls,
            model=response.model,
            usage={
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
            } if response.usage else {},
            finish_reason=choice.finish_reason or "stop",
        )

    async def complete_stream(
        self,
        messages: List[Message],
        tools: Optional[List[Dict]] = None,
        tool_choice: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncIterator[CompletionResult]:
        """Generate a streaming completion using OpenAI."""
        client = self._get_client()

        openai_messages = self._convert_messages(messages)
        openai_tools = self._convert_tools(tools)

        openai_tool_choice = None
        if tool_choice:
            if tool_choice in ("auto", "none", "required"):
                openai_tool_choice = tool_choice
            else:
                openai_tool_choice = {"type": "function", "function": {"name": tool_choice}}

        stream = await client.chat.completions.create(
            model=self._model,
            messages=openai_messages,
            tools=openai_tools,
            tool_choice=openai_tool_choice,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            **kwargs,
        )

        content_buffer = ""
        tool_calls_buffer = {}

        async for chunk in stream:
            choice = chunk.choices[0]

            if choice.delta.content:
                content_buffer += choice.delta.content
                yield CompletionResult(
                    content=choice.delta.content,
                    model=self._model,
                )

            if choice.delta.tool_calls:
                for tc in choice.delta.tool_calls:
                    index = tc.index
                    if index not in tool_calls_buffer:
                        tool_calls_buffer[index] = {
                            "id": tc.id,
                            "name": tc.function.name,
                            "arguments": "",
                        }
                    if tc.function.arguments:
                        tool_calls_buffer[index]["arguments"] += tc.function.arguments

        # Final result with complete tool calls
        final_tool_calls = []
        import json
        for tc_data in tool_calls_buffer.values():
            final_tool_calls.append(ToolCall(
                id=tc_data["id"],
                name=tc_data["name"],
                arguments=json.loads(tc_data["arguments"]) if tc_data["arguments"] else {},
            ))

        yield CompletionResult(
            content=content_buffer,
            tool_calls=final_tool_calls,
            model=self._model,
            finish_reason="stop",
        )


class OpenRouterProvider(OpenAIProvider):
    """OpenRouter provider (OpenAI-compatible API)."""

    DEFAULT_MODELS = [
        "anthropic/claude-sonnet-4.5",
        "anthropic/claude-opus-4.5",
        "openai/gpt-4o",
        "openai/gpt-4o-mini",
        "google/gemini-pro-1.5",
        "meta-llama/llama-3.1-405b",
        "mistralai/mistral-large",
    ]

    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        self._model = config.model or "anthropic/claude-sonnet-4.5"

    @property
    def name(self) -> str:
        return "openrouter"

    @property
    def models(self) -> List[str]:
        return self.DEFAULT_MODELS

    @property
    def current_model(self) -> str:
        return self._model

    def is_available(self) -> bool:
        api_key = self.config.api_key or get_llm_key("openrouter")
        return api_key is not None

    def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            api_key = self.config.api_key or get_llm_key("openrouter")
            if not api_key:
                raise RuntimeError(
                    "OpenRouter API key not configured. "
                    "Run: freefall config set-key openrouter <key>"
                )

            base_url = self.config.base_url or "https://openrouter.ai/api/v1"
            self._client = openai.AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                default_headers={
                    "HTTP-Referer": "https://github.com/freefall-win",
                    "X-Title": "Windows Freefall",
                },
            )
        return self._client


def create_openai_provider(config: LLMProviderConfig) -> OpenAIProvider:
    """Factory function to create OpenAI provider."""
    return OpenAIProvider(config)


def create_openrouter_provider(config: LLMProviderConfig) -> OpenRouterProvider:
    """Factory function to create OpenRouter provider."""
    return OpenRouterProvider(config)