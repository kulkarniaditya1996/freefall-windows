"""
Anthropic (Claude) LLM provider.
"""

import logging
from typing import List, Optional, AsyncIterator, Dict, Any

import anthropic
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


class AnthropicProvider(LLMProvider):
    """Anthropic Claude provider."""

    DEFAULT_MODELS = [
        "claude-sonnet-4-5",
        "claude-opus-4-5",
        "claude-3-5-sonnet-20241022",
        "claude-3-5-haiku-20241022",
        "claude-3-opus-20240229",
        "claude-3-sonnet-20240229",
        "claude-3-haiku-20240307",
    ]

    def __init__(self, config: LLMProviderConfig):
        self.config = config
        self._client: Optional[anthropic.AsyncAnthropic] = None
        self._model = config.model or "claude-sonnet-4-5"

    @property
    def name(self) -> str:
        return "anthropic"

    @property
    def models(self) -> List[str]:
        return self.DEFAULT_MODELS

    @property
    def current_model(self) -> str:
        return self._model

    def set_model(self, model: str) -> bool:
        if model in self.DEFAULT_MODELS or model.startswith("claude-"):
            self._model = model
            self.config.model = model
            return True
        return False

    def is_available(self) -> bool:
        """Check if API key is configured."""
        api_key = self.config.api_key or get_llm_key("anthropic")
        return api_key is not None

    def _get_client(self) -> anthropic.AsyncAnthropic:
        """Get or create Anthropic client."""
        if self._client is None:
            api_key = self.config.api_key or get_llm_key("anthropic")
            if not api_key:
                raise RuntimeError(
                    "Anthropic API key not configured. "
                    "Run: freefall config set-key anthropic <key>"
                )

            base_url = self.config.base_url
            self._client = anthropic.AsyncAnthropic(
                api_key=api_key,
                base_url=base_url,
            )
        return self._client

    def _convert_messages(self, messages: List[Message]) -> List[Dict[str, Any]]:
        """Convert our Message format to Anthropic format."""
        anthropic_messages = []

        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                # Anthropic handles system separately
                continue

            role = "user" if msg.role == MessageRole.USER else "assistant"

            if msg.tool_calls:
                # Assistant message with tool calls
                content = []
                if msg.content:
                    content.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    content.append({
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.name,
                        "input": tc.arguments,
                    })
                anthropic_messages.append({"role": role, "content": content})
            elif msg.role == MessageRole.TOOL:
                # Tool result
                anthropic_messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": msg.tool_call_id,
                        "content": msg.content,
                    }]
                })
            else:
                # Regular message
                anthropic_messages.append({"role": role, "content": msg.content})

        return anthropic_messages

    def _extract_system(self, messages: List[Message]) -> Optional[str]:
        """Extract system message if present."""
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                return msg.content
        return None

    async def complete(
        self,
        messages: List[Message],
        tools: Optional[List[Dict]] = None,
        tool_choice: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> CompletionResult:
        """Generate a completion using Anthropic."""
        client = self._get_client()

        system = self._extract_system(messages)
        anthropic_messages = self._convert_messages(messages)

        # Prepare tools
        anthropic_tools = None
        if tools:
            anthropic_tools = []
            for tool in tools:
                if tool.get("type") == "function":
                    fn = tool["function"]
                    anthropic_tools.append({
                        "name": fn["name"],
                        "description": fn.get("description", ""),
                        "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                    })

        # Prepare tool choice
        anthropic_tool_choice = None
        if tool_choice:
            if tool_choice == "auto":
                anthropic_tool_choice = {"type": "auto"}
            elif tool_choice == "any":
                anthropic_tool_choice = {"type": "any"}
            elif tool_choice == "none":
                anthropic_tool_choice = {"type": "none"}
            else:
                anthropic_tool_choice = {"type": "tool", "name": tool_choice}

        # Call API
        response = await client.messages.create(
            model=self._model,
            messages=anthropic_messages,
            system=system,
            tools=anthropic_tools,
            tool_choice=anthropic_tool_choice,
            temperature=temperature,
            max_tokens=max_tokens or 4096,
            **kwargs,
        )

        # Parse response
        content = ""
        tool_calls = []

        for block in response.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(
                    id=block.id,
                    name=block.name,
                    arguments=block.input,
                ))

        return CompletionResult(
            content=content,
            tool_calls=tool_calls,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            } if response.usage else {},
            finish_reason=response.stop_reason or "stop",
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
        """Generate a streaming completion using Anthropic."""
        client = self._get_client()

        system = self._extract_system(messages)
        anthropic_messages = self._convert_messages(messages)

        anthropic_tools = None
        if tools:
            anthropic_tools = []
            for tool in tools:
                if tool.get("type") == "function":
                    fn = tool["function"]
                    anthropic_tools.append({
                        "name": fn["name"],
                        "description": fn.get("description", ""),
                        "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                    })

        anthropic_tool_choice = None
        if tool_choice:
            if tool_choice == "auto":
                anthropic_tool_choice = {"type": "auto"}
            elif tool_choice == "any":
                anthropic_tool_choice = {"type": "any"}
            elif tool_choice == "none":
                anthropic_tool_choice = {"type": "none"}
            else:
                anthropic_tool_choice = {"type": "tool", "name": tool_choice}

        stream = await client.messages.create(
            model=self._model,
            messages=anthropic_messages,
            system=system,
            tools=anthropic_tools,
            tool_choice=anthropic_tool_choice,
            temperature=temperature,
            max_tokens=max_tokens or 4096,
            stream=True,
            **kwargs,
        )

        content_buffer = ""
        tool_calls_buffer = {}

        async for chunk in stream:
            if chunk.type == "content_block_delta":
                if chunk.delta.type == "text_delta":
                    content_buffer += chunk.delta.text
                    yield CompletionResult(
                        content=chunk.delta.text,
                        model=self._model,
                    )
                elif chunk.delta.type == "input_json_delta":
                    # Tool use input streaming
                    pass
            elif chunk.type == "content_block_start":
                if chunk.content_block.type == "tool_use":
                    tool_calls_buffer[chunk.index] = ToolCall(
                        id=chunk.content_block.id,
                        name=chunk.content_block.name,
                        arguments={},
                    )
            elif chunk.type == "message_delta":
                if chunk.usage:
                    yield CompletionResult(
                        content="",
                        model=self._model,
                        usage={
                            "input_tokens": chunk.usage.input_tokens,
                            "output_tokens": chunk.usage.output_tokens,
                        },
                    )

        # Final result with complete tool calls
        final_tool_calls = list(tool_calls_buffer.values())
        yield CompletionResult(
            content=content_buffer,
            tool_calls=final_tool_calls,
            model=self._model,
            finish_reason="stop",
        )


def create_anthropic_provider(config: LLMProviderConfig) -> AnthropicProvider:
    """Factory function to create Anthropic provider."""
    return AnthropicProvider(config)