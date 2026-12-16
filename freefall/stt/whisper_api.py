"""
OpenAI Whisper API STT implementation (cloud-based).
"""

import asyncio
import logging
from typing import AsyncIterator
import numpy as np
import httpx

from freefall.config import STTConfig
from freefall.stt.base import STTProvider, TranscriptionResult
from freefall.utils.logger import get_logger
from freefall.utils.keys import get_llm_key

logger = get_logger(__name__)


class WhisperAPISTT(STTProvider):
    """OpenAI Whisper API STT."""

    def __init__(self, config: STTConfig):
        self.config = config
        self._api_key: Optional[str] = None
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def name(self) -> str:
        return "whisper-api"

    def is_available(self) -> bool:
        """Check if API key is configured."""
        self._api_key = get_llm_key("openai")
        return self._api_key is not None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=30.0,
            )
        return self._client

    def _audio_to_wav(self, audio: np.ndarray, sample_rate: int) -> bytes:
        """Convert numpy audio to WAV bytes."""
        import io
        import wave

        # Ensure float32 normalized to int16
        if audio.dtype == np.float32:
            audio = (audio * 32767).astype(np.int16)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(audio.tobytes())
        return buf.getvalue()

    async def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> TranscriptionResult:
        """Transcribe using OpenAI Whisper API."""
        if not self.is_available():
            raise RuntimeError("OpenAI API key not configured. Run: freefall config set-key openai <key>")

        client = await self._get_client()
        wav_data = self._audio_to_wav(audio, sample_rate)

        files = {"file": ("audio.wav", wav_data, "audio/wav")}
        data = {
            "model": "whisper-1",
            "language": self.config.language or "",
            "response_format": "verbose_json",
        }

        response = await client.post("/audio/transcriptions", files=files, data=data)
        response.raise_for_status()
        result = response.json()

        return TranscriptionResult(
            text=result.get("text", "").strip(),
            language=result.get("language"),
            duration=len(audio) / sample_rate,
            is_final=True,
        )

    async def transcribe_stream(self, audio_chunks: AsyncIterator[np.ndarray]) -> AsyncIterator[TranscriptionResult]:
        """Stream transcribe (not natively supported by API, buffers chunks)."""
        buffer = []
        async for chunk in audio_chunks:
            buffer.append(chunk)

        if buffer:
            audio = np.concatenate(buffer)
            result = await self.transcribe(audio)
            yield result

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None