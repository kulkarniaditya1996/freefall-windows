"""
Local Whisper STT implementation using faster-whisper.

Provides offline speech-to-text with support for multiple model sizes.
"""

import asyncio
import logging
from typing import AsyncIterator, Optional
import numpy as np

from freefall.config import STTConfig
from freefall.stt.base import STTProvider, TranscriptionResult
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class WhisperLocalSTT(STTProvider):
    """Local Whisper STT using faster-whisper."""

    # Model sizes and their approximate VRAM requirements
    MODEL_SIZES = {
        "tiny": {"params": 39, "vram_mb": 1000},
        "base": {"params": 74, "vram_mb": 1500},
        "small": {"params": 244, "vram_mb": 2500},
        "medium": {"params": 769, "vram_mb": 5500},
        "large-v3": {"params": 1550, "vram_mb": 10000},
    }

    def __init__(self, config: STTConfig):
        self.config = config
        self._model = None
        self._model_loaded = False
        self._load_lock = asyncio.Lock()

    @property
    def name(self) -> str:
        return "whisper-local"

    def is_available(self) -> bool:
        """Check if faster-whisper is installed and model can be loaded."""
        try:
            import faster_whisper
            return True
        except ImportError:
            logger.warning("faster-whisper not installed. Run: pip install faster-whisper")
            return False

    def _get_device(self) -> str:
        """Determine the device to use for inference."""
        if self.config.device != "auto":
            return self.config.device

        # Auto-detect: try CUDA first, fallback to CPU
        try:
            import torch
            if torch.cuda.is_available():
                return "cuda"
        except ImportError:
            pass
        return "cpu"

    def _get_compute_type(self, device: str) -> str:
        """Get the compute type for the device."""
        if device == "cuda":
            return "float16"
        return "int8"  # Faster on CPU

    async def _load_model(self) -> None:
        """Load the Whisper model asynchronously."""
        if self._model_loaded:
            return

        async with self._load_lock:
            if self._model_loaded:
                return

            try:
                from faster_whisper import WhisperModel

                device = self._get_device()
                compute_type = self._get_compute_type(device)

                logger.info(f"Loading Whisper model '{self.config.model}' on {device} ({compute_type})...")

                # Run model loading in thread pool to avoid blocking
                loop = asyncio.get_event_loop()
                self._model = await loop.run_in_executor(
                    None,
                    lambda: WhisperModel(
                        self.config.model,
                        device=device,
                        compute_type=compute_type,
                        download_root=None,  # Use default cache
                    )
                )

                self._model_loaded = True
                logger.info(f"Whisper model '{self.config.model}' loaded successfully")

            except Exception as e:
                logger.error(f"Failed to load Whisper model: {e}")
                raise

    async def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> TranscriptionResult:
        """Transcribe audio to text using local Whisper."""
        await self._load_model()

        # Ensure audio is float32 and normalized
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        # Resample if needed (Whisper expects 16kHz)
        if sample_rate != 16000:
            audio = self._resample(audio, sample_rate, 16000)
            sample_rate = 16000

        # Run transcription in thread pool
        loop = asyncio.get_event_loop()

        def _transcribe():
            segments, info = self._model.transcribe(
                audio,
                language=self.config.language,
                beam_size=self.config.beam_size,
                vad_filter=self.config.vad_filter,
                vad_parameters=dict(min_silence_duration_ms=500),
            )
            text = " ".join(seg.text for seg in segments).strip()
            return text, info

        text, info = await loop.run_in_executor(None, _transcribe)

        return TranscriptionResult(
            text=text,
            language=info.language if info else None,
            language_probability=info.language_probability if info else None,
            duration=len(audio) / sample_rate,
            is_final=True,
        )

    async def transcribe_stream(self, audio_chunks: AsyncIterator[np.ndarray]) -> AsyncIterator[TranscriptionResult]:
        """Stream transcribe audio chunks (simulated - faster-whisper doesn't natively stream)."""
        # For true streaming, we'd need a different approach (e.g., whisper.cpp with streaming)
        # This implementation buffers chunks and transcribes periodically
        buffer = []
        buffer_duration = 0.0
        min_buffer_duration = 2.0  # seconds

        async for chunk in audio_chunks:
            buffer.append(chunk)
            buffer_duration += len(chunk) / 16000

            if buffer_duration >= min_buffer_duration:
                # Concatenate buffer and transcribe
                audio = np.concatenate(buffer)
                result = await self.transcribe(audio)
                result.is_final = False
                yield result

                # Keep last 0.5s for context
                keep_samples = int(0.5 * 16000)
                if len(audio) > keep_samples:
                    buffer = [audio[-keep_samples:]]
                    buffer_duration = 0.5
                else:
                    buffer = []
                    buffer_duration = 0.0

        # Transcribe remaining buffer
        if buffer:
            audio = np.concatenate(buffer)
            result = await self.transcribe(audio)
            result.is_final = True
            yield result

    def _resample(self, audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        """Resample audio using scipy if available, otherwise simple linear interpolation."""
        if orig_sr == target_sr:
            return audio

        try:
            from scipy.signal import resample
            num_samples = int(len(audio) * target_sr / orig_sr)
            return resample(audio, num_samples)
        except ImportError:
            # Simple linear interpolation fallback
            ratio = target_sr / orig_sr
            new_length = int(len(audio) * ratio)
            indices = np.arange(new_length) / ratio
            return np.interp(indices, np.arange(len(audio)), audio)


def create_stt_provider(config: STTConfig) -> STTProvider:
    """Factory function to create STT provider based on config."""
    if config.provider == "whisper-local":
        return WhisperLocalSTT(config)
    elif config.provider == "whisper-api":
        from freefall.stt.whisper_api import WhisperAPISTT
        return WhisperAPISTT(config)
    elif config.provider == "windows":
        from freefall.stt.windows_stt import WindowsSTT
        return WindowsSTT(config)
    else:
        raise ValueError(f"Unknown STT provider: {config.provider}")