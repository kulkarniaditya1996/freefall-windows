"""
Ollama LLM provider for local models.
"""

import logging
from typing import List, Optional, AsyncIterator, Dict, Any
import json

import httpx
from freefall.config import LLMProviderConfig
from freefall.llm.base import (
    LLMProvider,
    Message,
    CompletionResult,
    ToolCall,
    MessageRole,
)
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class OllamaProvider(LLMProvider):
    """Ollama provider for local models."""

    DEFAULT_MODELS = [
        "llama3.1",
        "llama3.1:8b",
        "llama3.1:70b",
        "mistral",
        "mistral:7b",
        "codellama",
        "phi3",
        "gemma2",
        "qwen2.5",
    ]

    def __init__(self, config: LLMProviderConfig):
        self.config = config
        self._client: Optional[httpx.AsyncClient] = None
        self._model = config.model or "llama3.1"
        self._base_url = config.base_url or "http://localhost:11434"
        self._available_models: List[str] = []

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def models(self) -> List[str]:
        return self._available_models or self.DEFAULT_MODELS

    @property
    def current_model(self) -> str:
        return self._model

    def set_model(self, model: str) -> bool:
        self._model = model
        self.config.model = model
        return True

    def is_available(self) -> bool:
        """Check if Ollama server is running."""
        # We'll check lazily on first request
        return True

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=120.0,
            )
        return self._client

    async def _check_server(self) -> bool:
        """Check if Ollama server is available and fetch models."""
        try:
            client = self._get_client()
            response = await client.get("/api/tags")
            if response.status_code == 200:
                data = response.json()
                self._available_models = [m["name"] for m in data.get("models", [])]
                return True
        except Exception as e:
            logger.warning(f"Ollama server not available: {e}")
        return False

    def _convert_messages(self, messages: List[Message]) -> List[Dict[str, Any]]:
        """Convert our Message format to Ollama format."""
        ollama_messages = []

        for msg in messages:
            role = msg.role.value

            if msg.role == MessageRole.SYSTEM:
                role = "system"

            if msg.tool_calls:
                # Assistant with tool calls - Ollama doesn't natively support tools
                # We'll include tool calls in content
                content = msg.content or ""
                for tc in msg.tool_calls:
                    content += f"\n[Tool Call: {tc.name}({tc.arguments})]"
                ollama_messages.append({"role": role, "content": content})
            elif msg.role == MessageRole.TOOL:
                # Tool result
                ollama_messages.append({
                    "role": "tool",
                    "content": msg.content,
                })
            else:
                ollama_messages.append({"role": role, "content": msg.content})

        return ollama_messages

    async def complete(
        self,
        messages: List[Message],
        tools: Optional[List[Dict]] = None,
        tool_choice: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> CompletionResult:
        """Generate a completion using Ollama."""
        # Check server availability
        if not await self._check_server():
            raise RuntimeError(
                f"Ollama server not available at {self._base_url}. "
                "Make sure Ollama is running: ollama serve"
            )

        # Check if model is available
        if self._available_models and self._model not in self._available_models:
            logger.warning(f"Model {self._model} not in available models: {self._available_models}")

        client = self._get_client()

        ollama_messages = self._convert_messages(messages)

        # Prepare request
        request_data = {
            "model": self._model,
            "messages": ollama_messages,
            "stream": False,
            "options": {
                "temperature": temperature,
            }
        }

        if max_tokens:
            request_data["options"]["num_predict"] = max_tokens

        # Note: Ollama doesn't support tools natively in chat API
        # Tools would need to be handled via prompt engineering

        response = await client.post("/api/chat", json=request_data)
        response.raise_for_status()
        data = response.json()

        # Parse response
        content = data.get("message", {}).get("content", "")

        # Try to extract tool calls from content (prompt engineering approach)
        tool_calls = self._extract_tool_calls(content)

        return CompletionResult(
            content=content,
            tool_calls=tool_calls,
            model=self._model,
            usage={
                "input_tokens": data.get("prompt_eval_count", 0),
                "output_tokens": data.get("eval_count", 0),
            },
            finish_reason=data.get("done_reason", "stop"),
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
        """Generate a streaming completion using Ollama."""
        if not await self._check_server():
            raise RuntimeError(
                f"Ollama server not available at {self._base_url}. "
                "Make sure Ollama is running: ollama serve"
            )

        client = self._get_client()

        ollama_messages = self._convert_messages(messages)

        request_data = {
            "model": self._model,
            "messages": ollama_messages,
            "stream": True,
            "options": {
                "temperature": temperature,
            }
        }

        if max_tokens:
            request_data["options"]["num_predict"] = max_tokens

        async with client.stream("POST", "/api/chat", json=request_data) as response:
            response.raise_for_status()

            content_buffer = ""
            async for line in response.aiter_lines():
                if not line.strip():
                    continue

                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if "message" in data and "content" in data["message"]:
                    chunk_content = data["message"]["content"]
                    content_buffer += chunk_content
                    yield CompletionResult(
                        content=chunk_content,
                        model=self._model,
                    )

                if data.get("done"):
                    # Final chunk with usage
                    yield CompletionResult(
                        content=content_buffer,
                        model=self._model,
                        usage={
                            "input_tokens": data.get("prompt_eval_count", 0),
                            "output_tokens": data.get("eval_count", 0),
                        },
                        finish_reason=data.get("done_reason", "stop"),
                    )

    def _extract_tool_calls(self, content: str) -> List[ToolCall]:
        """Extract tool calls from content (for models that output them in text)."""
        tool_calls = []

        # Look for patterns like [Tool Call: name(args)]
        import re
        pattern = r'\[Tool Call:\s*(\w+)\((.*?)\)\]'
        matches = re.findall(pattern, content)

        for name, args_str in matches:
            try:
                args = json.loads(args_str) if args_str else {}
            except json.JSONDecodeError:
                args = {"raw": args_str}

            tool_calls.append(ToolCall(
                id=f"call_{len(tool_calls)}",
                name=name,
                arguments=args,
            ))

        return tool_calls

    async def pull_model(self, model: str) -> bool:
        """Pull a model from Ollama registry."""
        try:
            client = self._get_client()
            response = await client.post("/api/pull", json={"name": model})
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Failed to pull model {model}: {e}")
            return False

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


def create_ollama_provider(config: LLMProviderConfig) -> OllamaProvider:
    """Factory function to create Ollama provider."""
    return OllamaProvider(config)