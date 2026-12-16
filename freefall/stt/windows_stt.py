"""
Windows built-in Speech Recognition STT implementation.

Uses Windows.Media.SpeechRecognition (requires Windows 10/11).
"""

import asyncio
import logging
from typing import AsyncIterator, Optional
import numpy as np

from freefall.config import STTConfig
from freefall.stt.base import STTProvider, TranscriptionResult
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class WindowsSTT(STTProvider):
    """Windows built-in Speech Recognition."""

    def __init__(self, config: STTConfig):
        self.config = config
        self._recognizer = None
        self._running = False

    @property
    def name(self) -> str:
        return "windows"

    def is_available(self) -> bool:
        """Check if Windows Speech Recognition is available."""
        try:
            import winrt.windows.media.speechrecognition as speech_recognition
            return True
        except ImportError:
            logger.warning("winrt not available. Install: pip install pywinrt")
            return False

    async def _initialize(self):
        """Initialize the Windows speech recognizer."""
        if self._recognizer is not None:
            return

        try:
            import winrt.windows.media.speechrecognition as speech_recognition
            import winrt.windows.globalization as globalization

            self._recognizer = speech_recognition.SpeechRecognizer()

            # Set language
            if self.config.language:
                lang = globalization.Language(self.config.language)
                self._recognizer.recognizer_language = lang

            # Compile constraints (dictation mode)
            await self._recognizer.compile_constraints_async()

        except Exception as e:
            logger.error(f"Failed to initialize Windows Speech Recognition: {e}")
            raise

    async def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> TranscriptionResult:
        """Transcribe using Windows Speech Recognition."""
        # Windows Speech Recognition works differently - it's designed for live mic input
        # For file-based transcription, we'd need to use a different approach
        raise NotImplementedError(
            "Windows STT is designed for live microphone input. "
            "Use 'whisper-local' or 'whisper-api' for file transcription."
        )

    async def transcribe_stream(self, audio_chunks: AsyncIterator[np.ndarray]) -> AsyncIterator[TranscriptionResult]:
        """Stream transcribe from live microphone."""
        await self._initialize()

        self._running = True

        try:
            # Start continuous recognition
            result = await self._recognizer.continuous_recognition_session.start_async()

            while self._running:
                # This is a simplified version - real implementation would handle events
                await asyncio.sleep(0.1)

        except Exception as e:
            logger.error(f"Windows STT error: {e}")
        finally:
            if self._recognizer and self._recognizer.continuous_recognition_session:
                await self._recognizer.continuous_recognition_session.stop_async()

    def stop(self):
        """Stop recognition."""
        self._running = False