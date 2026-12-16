"""
Base interface for Text-to-Speech providers.
"""

from abc import ABC, abstractmethod
from typing import Optional, AsyncIterator
import numpy as np


class TTSProvider(ABC):
    """Abstract base class for TTS providers."""

    @abstractmethod
    async def speak(self, text: str, blocking: bool = True) -> None:
        """
        Speak text aloud.

        Args:
            text: Text to speak
            blocking: Whether to wait until speech completes
        """
        pass

    @abstractmethod
    async def speak_stream(self, text: str) -> AsyncIterator[np.ndarray]:
        """
        Stream audio chunks for text.

        Args:
            text: Text to speak

        Yields:
            Audio chunks as numpy arrays
        """
        pass

    @abstractmethod
    def stop(self) -> None:
        """Stop any ongoing speech."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the TTS provider is available."""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name."""
        pass

    @abstractmethod
    def get_voices(self) -> list[dict]:
        """Get list of available voices."""
        pass

    @abstractmethod
    def set_voice(self, voice_id: str) -> bool:
        """Set the voice by ID."""
        pass

    @abstractmethod
    def set_rate(self, rate: int) -> None:
        """Set speech rate (words per minute)."""
        pass

    @abstractmethod
    def set_volume(self, volume: float) -> None:
        """Set volume (0.0 to 1.0)."""
        pass