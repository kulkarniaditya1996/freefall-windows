"""
STT (Speech-to-Text) package for Windows Freefall.
"""

from freefall.stt.base import STTProvider, TranscriptionResult
from freefall.stt.whisper_local import WhisperLocalSTT, create_stt_provider
from freefall.stt.whisper_api import WhisperAPISTT
from freefall.stt.windows_stt import WindowsSTT

__all__ = [
    "STTProvider",
    "TranscriptionResult",
    "WhisperLocalSTT",
    "WhisperAPISTT",
    "WindowsSTT",
    "create_stt_provider",
]