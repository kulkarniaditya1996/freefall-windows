"""
Google Gemini LLM provider (using new google-genai SDK).
"""

import logging
from typing import List, Optional, AsyncIterator, Dict, Any

from google import genai
from google.genai import types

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


class GoogleProvider(LLMProvider):
    """Google Gemini provider using google-genai SDK."""

    DEFAULT_MODELS = [
        "gemini-1.5-pro",
        "gemini-1.5-flash",
        "gemini-1.0-pro",
    ]

    def __init__(self, config: LLMProviderConfig):
        self.config = config
        self._client: Optional[genai.Client] = None
        self._model_name = config.model or "gemini-1.5-pro"
        self._configured = False

    @property
    def name(self) -> str:
        return "google"

    @property
    def models(self) -> List[str]:
        return self.DEFAULT_MODELS

    @property
    def current_model(self) -> str:
        return self._model_name

    def set_model(self, model: str) -> bool:
        if model in self.DEFAULT_MODELS or model.startswith("gemini"):
            self._model_name = model
            self.config.model = model
            self._client = None  # Force re-creation
            return True
        return False

    def is_available(self) -> bool:
        """Check if API key is configured."""
        api_key = self.config.api_key or get_llm_key("google")
        return api_key is not None

    def _configure(self) -> None:
        """Configure the Gemini API client."""
        if self._configured:
            return

        api_key = self.config.api_key or get_llm_key("google")
        if not api_key:
            raise RuntimeError(
                "Google API key not configured. "
                "Run: freefall config set-key google <key>"
            )

        self._client = genai.Client(api_key=api_key)
        self._configured = True

    def _get_client(self) -> genai.Client:
        """Get or create the GenAI client."""
        self._configure()
        return self._client

    def _convert_messages(self, messages: List[Message]) -> List[types.Content]:
        """Convert our Message format to Gemini format."""
        contents = []

        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                # System instruction is handled separately in generate_content
                continue

            role = "user" if msg.role == MessageRole.USER else "model"

            if msg.role == MessageRole.TOOL:
                # Tool result
                contents.append(types.Content(
                    role="model",
                    parts=[types.Part.from_function_response(
                        name=msg.name or "",
                        response={"result": msg.content}
                    )]
                ))
            elif msg.tool_calls:
                # Assistant with tool calls
                parts = []
                if msg.content:
                    parts.append(types.Part.from_text(text=msg.content))
                for tc in msg.tool_calls:
                    # Handle both ToolCall objects and dicts
                    if isinstance(tc, dict):
                        name = tc.get("name", "")
                        args = tc.get("arguments", {})
                        thought_sig = tc.get("thought_signature")
                    else:
                        name = tc.name
                        args = tc.arguments
                        thought_sig = getattr(tc, 'thought_signature', None)
                    # Create Part with function_call and thought_signature
                    # thought_signature is required for tools to work correctly in newer google-genai SDK
                    function_call = types.FunctionCall(name=name, args=args)
                    parts.append(types.Part(
                        function_call=function_call,
                        thought_signature=thought_sig if thought_sig else b""
                    ))
                contents.append(types.Content(role="model", parts=parts))
            else:
                # Regular message
                contents.append(types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.content)]
                ))

        return contents

    def _convert_tools(self, tools: Optional[List[Dict]]) -> Optional[List[types.FunctionDeclaration]]:
        """Convert our tool format to Gemini function declarations."""
        if not tools:
            return None

        function_declarations = []
        for tool in tools:
            if tool.get("type") == "function":
                fn = tool["function"]
                function_declarations.append(types.FunctionDeclaration(
                    name=fn["name"],
                    description=fn.get("description", ""),
                    parameters=fn.get("parameters", {"type": "object", "properties": {}}),
                ))

        return function_declarations if function_declarations else None

    async def complete(
        self,
        messages: List[Message],
        tools: Optional[List[Dict]] = None,
        tool_choice: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> CompletionResult:
        """Generate a completion using Gemini."""
        client = self._get_client()

        # Extract system message
        system_instruction = None
        user_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system_instruction = msg.content
            else:
                user_messages.append(msg)

        contents = self._convert_messages(user_messages)
        function_declarations = self._convert_tools(tools)

        # Build config
        config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_tokens or 4096,
            tools=[types.Tool(function_declarations=function_declarations)] if function_declarations else None,
            system_instruction=system_instruction,
            # Disable automatic function calling to avoid thought_signature issues
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

        # Call API
        response = await client.aio.models.generate_content(
            model=self._model_name,
            contents=contents,
            config=config,
        )

        # Parse response
        content = ""
        tool_calls = []

        if response.candidates:
            candidate = response.candidates[0]
            for part in candidate.content.parts:
                if part.text:
                    content += part.text
                if part.function_call:
                    fc = part.function_call
                    # Capture thought_signature from the model's response
                    thought_sig = getattr(part, 'thought_signature', None)
                    tool_calls.append(ToolCall(
                        id=fc.name,
                        name=fc.name,
                        arguments=dict(fc.args) if fc.args else {},
                        thought_signature=thought_sig,
                    ))

        # Get usage metadata
        usage = {}
        if response.usage_metadata:
            usage = {
                "input_tokens": response.usage_metadata.prompt_token_count,
                "output_tokens": response.usage_metadata.candidates_token_count,
            }

        return CompletionResult(
            content=content,
            tool_calls=tool_calls,
            model=self._model_name,
            usage=usage,
            finish_reason="stop",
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
        """Generate a streaming completion using Gemini."""
        client = self._get_client()

        # Extract system message
        system_instruction = None
        user_messages = []
        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system_instruction = msg.content
            else:
                user_messages.append(msg)

        contents = self._convert_messages(user_messages)
        function_declarations = self._convert_tools(tools)

        # Note: Streaming with tools is complex, use non-streaming for tool calls
        if function_declarations:
            result = await self.complete(messages, tools, tool_choice, temperature, max_tokens, **kwargs)
            yield result
            return

        # Build config for streaming
        config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_tokens or 4096,
            system_instruction=system_instruction,
            # Disable automatic function calling to avoid thought_signature issues
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

        # Stream without tools
        content_buffer = ""
        async for chunk in await client.aio.models.generate_content_stream(
            model=self._model_name,
            contents=contents,
            config=config,
        ):
            if chunk.text:
                content_buffer += chunk.text
                yield CompletionResult(
                    content=chunk.text,
                    model=self._model_name,
                )

        # Final usage
        usage = {}
        # Note: Streaming doesn't always provide usage metadata in chunks

        yield CompletionResult(
            content=content_buffer,
            model=self._model_name,
            usage=usage,
            finish_reason="stop",
        )


def create_google_provider(config: LLMProviderConfig) -> GoogleProvider:
    """Factory function to create Google provider."""
    return GoogleProvider(config)