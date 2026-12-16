"""
TTS (Text-to-Speech) package for Windows Freefall.
"""

from freefall.tts.base import TTSProvider
from freefall.tts.pyttsx3_engine import Pyttsx3TTS, WindowsSAPITTS, create_tts_provider

__all__ = [
    "TTSProvider",
    "Pyttsx3TTS",
    "WindowsSAPITTS",
    "create_tts_provider",
]