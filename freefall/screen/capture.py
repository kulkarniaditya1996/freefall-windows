"""
Screen capture module for Windows Freefall.

Uses mss for fast cross-platform screen capture.
Provides screenshot functionality for visual context.
"""

import logging
import base64
from io import BytesIO
from typing import Optional, Tuple
from dataclasses import dataclass

import mss
import mss.tools
from PIL import Image
import numpy as np

from freefall.config import ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class Screenshot:
    """Screenshot data."""
    image: Image.Image
    monitor: dict  # Monitor info from mss
    timestamp: float

    def to_base64(self, format: str = "PNG", quality: int = 80) -> str:
        """Convert to base64 string."""
        buf = BytesIO()
        if format.upper() == "JPEG":
            self.image.save(buf, format="JPEG", quality=quality)
        else:
            self.image.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    def to_bytes(self, format: str = "PNG", quality: int = 80) -> bytes:
        """Convert to bytes."""
        buf = BytesIO()
        if format.upper() == "JPEG":
            self.image.save(buf, format="JPEG", quality=quality)
        else:
            self.image.save(buf, format="PNG")
        return buf.getvalue()

    def resize(self, max_width: int = 1920, max_height: int = 1080) -> "Screenshot":
        """Resize screenshot maintaining aspect ratio."""
        img = self.image
        if img.width > max_width or img.height > max_height:
            img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
        return Screenshot(image=img, monitor=self.monitor, timestamp=self.timestamp)

    def crop(self, left: int, top: int, right: int, bottom: int) -> "Screenshot":
        """Crop screenshot."""
        img = self.image.crop((left, top, right, bottom))
        return Screenshot(image=img, monitor=self.monitor, timestamp=self.timestamp)


class ScreenCapture:
    """Screen capture using mss."""

    def __init__(self, config: ScreenConfig):
        self.config = config
        self._sct: Optional[mss.mss] = None
        self._monitors: list = []

    def initialize(self) -> None:
        """Initialize screen capture."""
        if self._sct is not None:
            return

        self._sct = mss.mss()
        self._monitors = self._sct.monitors
        logger.info(f"Screen capture initialized with {len(self._monitors) - 1} monitor(s)")

    def get_monitors(self) -> list:
        """Get list of monitors."""
        self.initialize()
        return self._monitors[1:]  # Skip index 0 (all monitors combined)

    def capture_monitor(self, monitor_index: int = 0) -> Screenshot:
        """Capture a specific monitor."""
        self.initialize()

        if monitor_index >= len(self._monitors) - 1:
            monitor_index = 0

        monitor = self._monitors[monitor_index + 1]  # +1 to skip "all monitors"
        screenshot = self._sct.grab(monitor)

        # Convert to PIL Image
        img = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

        return Screenshot(
            image=img,
            monitor=monitor,
            timestamp=time.time(),
        )

    def capture_all(self) -> Screenshot:
        """Capture all monitors combined."""
        self.initialize()
        monitor = self._monitors[0]  # Index 0 is all monitors combined
        screenshot = self._sct.grab(monitor)

        img = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

        return Screenshot(
            image=img,
            monitor=monitor,
            timestamp=time.time(),
        )

    def capture_region(self, left: int, top: int, width: int, height: int) -> Screenshot:
        """Capture a specific region."""
        self.initialize()
        monitor = {"left": left, "top": top, "width": width, "height": height}
        screenshot = self._sct.grab(monitor)

        img = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

        return Screenshot(
            image=img,
            monitor=monitor,
            timestamp=time.time(),
        )

    def capture_window(self, window_rect: Tuple[int, int, int, int]) -> Screenshot:
        """Capture a specific window by rectangle."""
        left, top, right, bottom = window_rect
        return self.capture_region(left, top, right - left, bottom - top)

    def close(self) -> None:
        """Close screen capture."""
        if self._sct:
            self._sct.close()
            self._sct = None


import time  # Moved here to avoid circular import


# Singleton instance
_capture_instance: Optional[ScreenCapture] = None


def get_capture(config: Optional[ScreenConfig] = None) -> ScreenCapture:
    """Get or create ScreenCapture singleton."""
    global _capture_instance
    if _capture_instance is None:
        if config is None:
            from freefall.config import load_config
            config = load_config().screen
        _capture_instance = ScreenCapture(config)
    return _capture_instance