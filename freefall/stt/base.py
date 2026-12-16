"""
Base interface for Speech-to-Text providers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, AsyncIterator
import numpy as np


@dataclass
class TranscriptionResult:
    """Result of a transcription."""
    text: str
    language: Optional[str] = None
    language_probability: Optional[float] = None
    duration: float = 0.0
    is_final: bool = True


class STTProvider(ABC):
    """Abstract base class for STT providers."""

    @abstractmethod
    async def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> TranscriptionResult:
        """
        Transcribe audio to text.

        Args:
            audio: Audio data as numpy array (float32, -1 to 1)
            sample_rate: Sample rate of audio (default 16000)

        Returns:
            TranscriptionResult with the transcribed text
        """
        pass

    @abstractmethod
    async def transcribe_stream(self, audio_chunks: AsyncIterator[np.ndarray]) -> AsyncIterator[TranscriptionResult]:
        """
        Transcribe streaming audio chunks.

        Args:
            audio_chunks: Async iterator of audio chunks

        Yields:
            TranscriptionResult for each chunk
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the STT provider is available/ready."""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name."""
        pass