"""
pyttsx3 TTS implementation (cross-platform, uses system TTS engines).

On Windows, uses SAPI5. On macOS, uses NSSpeechSynthesizer. On Linux, uses espeak.
"""

import asyncio
import logging
from typing import AsyncIterator
import numpy as np

from freefall.config import TTSConfig
from freefall.tts.base import TTSProvider
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class Pyttsx3TTS(TTSProvider):
    """pyttsx3 TTS engine."""

    def __init__(self, config: TTSConfig):
        self.config = config
        self._engine = None
        self._voice_id = config.voice_id
        self._rate = config.rate
        self._volume = config.volume
        self._speaking = False
        self._stop_requested = False

    @property
    def name(self) -> str:
        return "pyttsx3"

    def is_available(self) -> bool:
        """Check if pyttsx3 is installed."""
        try:
            import pyttsx3
            return True
        except ImportError:
            logger.warning("pyttsx3 not installed. Run: pip install pyttsx3")
            return False

    def _get_engine(self):
        """Get or create the pyttsx3 engine."""
        if self._engine is None:
            import pyttsx3
            self._engine = pyttsx3.init()
            self._apply_settings()
        return self._engine

    def _apply_settings(self) -> None:
        """Apply current settings to engine."""
        if self._engine is None:
            return

        if self._voice_id:
            try:
                self._engine.setProperty("voice", self._voice_id)
            except Exception as e:
                logger.warning(f"Failed to set voice {self._voice_id}: {e}")

        self._engine.setProperty("rate", self._rate)
        self._engine.setProperty("volume", self._volume)

    def get_voices(self) -> list[dict]:
        """Get list of available voices."""
        engine = self._get_engine()
        voices = engine.getProperty("voices")
        return [
            {
                "id": v.id,
                "name": v.name,
                "languages": getattr(v, "languages", []),
                "gender": getattr(v, "gender", "unknown"),
                "age": getattr(v, "age", 0),
            }
            for v in voices
        ]

    def set_voice(self, voice_id: str) -> bool:
        """Set the voice by ID."""
        engine = self._get_engine()
        try:
            engine.setProperty("voice", voice_id)
            self._voice_id = voice_id
            return True
        except Exception as e:
            logger.warning(f"Failed to set voice {voice_id}: {e}")
            return False

    def set_rate(self, rate: int) -> None:
        """Set speech rate (words per minute)."""
        self._rate = rate
        if self._engine:
            self._engine.setProperty("rate", rate)

    def set_volume(self, volume: float) -> None:
        """Set volume (0.0 to 1.0)."""
        self._volume = max(0.0, min(1.0, volume))
        if self._engine:
            self._engine.setProperty("volume", self._volume)

    async def speak(self, text: str, blocking: bool = True) -> None:
        """Speak text aloud."""
        if not text.strip():
            return

        engine = self._get_engine()
        self._speaking = True
        self._stop_requested = False

        # Run in thread pool to avoid blocking
        loop = asyncio.get_event_loop()

        def _speak():
            engine.say(text)
            engine.runAndWait()

        if blocking:
            await loop.run_in_executor(None, _speak)
        else:
            # Non-blocking: start in background
            loop.run_in_executor(None, _speak)

        self._speaking = False

    async def speak_stream(self, text: str) -> AsyncIterator[np.ndarray]:
        """
        Stream audio chunks (not natively supported by pyttsx3).

        This is a placeholder - pyttsx3 doesn't provide streaming audio output.
        For true streaming, consider using edge-tts or other streaming TTS.
        """
        logger.warning("pyttsx3 doesn't support streaming audio output")
        await self.speak(text, blocking=True)
        # Yield empty array as placeholder
        yield np.array([], dtype=np.float32)

    def stop(self) -> None:
        """Stop any ongoing speech."""
        self._stop_requested = True
        if self._engine and self._speaking:
            try:
                self._engine.stop()
            except Exception:
                pass
        self._speaking = False


class WindowsSAPITTS(TTSProvider):
    """Direct Windows SAPI TTS (alternative to pyttsx3 on Windows)."""

    def __init__(self, config: TTSConfig):
        self.config = config
        self._voice = None
        self._rate = config.rate
        self._volume = config.volume

    @property
    def name(self) -> str:
        return "windows-sapi"

    def is_available(self) -> bool:
        """Check if Windows SAPI is available."""
        try:
            import win32com.client
            return True
        except ImportError:
            logger.warning("pywin32 not installed. Run: pip install pywin32")
            return False

    def _get_voice(self):
        """Get or create SAPI voice."""
        if self._voice is None:
            import win32com.client
            self._voice = win32com.client.Dispatch("SAPI.SpVoice")
            self._apply_settings()
        return self._voice

    def _apply_settings(self) -> None:
        """Apply settings to SAPI voice."""
        if self._voice is None:
            return

        if self._voice_id:
            # Find and set voice
            for voice in self._voice.GetVoices():
                if voice.Id == self._voice_id:
                    self._voice.Voice = voice
                    break

        # Rate: -10 to 10 (default 0)
        sapi_rate = max(-10, min(10, (self._rate - 200) // 20))
        self._voice.Rate = sapi_rate

        # Volume: 0 to 100
        self._voice.Volume = int(self._volume * 100)

    def get_voices(self) -> list[dict]:
        """Get list of available SAPI voices."""
        voice = self._get_voice()
        voices = []
        for v in voice.GetVoices():
            voices.append({
                "id": v.Id,
                "name": v.GetDescription(),
                "attributes": v.GetAttribute("Gender") if hasattr(v, "GetAttribute") else "unknown",
            })
        return voices

    def set_voice(self, voice_id: str) -> bool:
        """Set the voice by ID."""
        voice = self._get_voice()
        try:
            for v in voice.GetVoices():
                if v.Id == voice_id:
                    voice.Voice = v
                    self._voice_id = voice_id
                    return True
            return False
        except Exception as e:
            logger.warning(f"Failed to set voice {voice_id}: {e}")
            return False

    def set_rate(self, rate: int) -> None:
        """Set speech rate."""
        self._rate = rate
        self._apply_settings()

    def set_volume(self, volume: float) -> None:
        """Set volume."""
        self._volume = max(0.0, min(1.0, volume))
        self._apply_settings()

    async def speak(self, text: str, blocking: bool = True) -> None:
        """Speak text using SAPI."""
        if not text.strip():
            return

        voice = self._get_voice()

        # SAPI Speak flags
        SVSFlagsAsync = 1
        flags = 0 if blocking else SVSFlagsAsync

        loop = asyncio.get_event_loop()

        def _speak():
            voice.Speak(text, flags)
            if blocking:
                voice.WaitUntilDone(-1)

        await loop.run_in_executor(None, _speak)

    async def speak_stream(self, text: str) -> AsyncIterator[np.ndarray]:
        """Stream not supported with SAPI."""
        logger.warning("Windows SAPI doesn't support streaming audio output")
        await self.speak(text, blocking=True)
        yield np.array([], dtype=np.float32)

    def stop(self) -> None:
        """Stop speech."""
        if self._voice:
            try:
                self._voice.Speak("", 1)  # Empty async speak to interrupt
            except Exception:
                pass


def create_tts_provider(config: TTSConfig) -> TTSProvider:
    """Factory function to create TTS provider based on config."""
    if config.provider == "pyttsx3":
        return Pyttsx3TTS(config)
    elif config.provider == "windows-sapi":
        return WindowsSAPITTS(config)
    else:
        raise ValueError(f"Unknown TTS provider: {config.provider}")