"""
Global hotkey listener for Windows Freefall.

Uses pynput for cross-platform global hotkey support.
Listens for Ctrl+Space (hold to talk).
"""

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Awaitable

from pynput import keyboard
from freefall.config import HotkeyConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class HotkeyEvent:
    """Hotkey event data."""
    pressed: bool
    timestamp: float
    duration: float = 0.0


class HotkeyListener:
    """Global hotkey listener for push-to-talk functionality."""

    def __init__(
        self,
        config: HotkeyConfig,
        on_press: Callable[[], Awaitable[None]],
        on_release: Callable[[float], Awaitable[None]],
    ):
        self.config = config
        self.on_press = on_press
        self.on_release = on_release

        self._listener: Optional[keyboard.Listener] = None
        self._pressed_time: Optional[float] = None
        self._running = False
        self._press_event = asyncio.Event()
        self._release_event = asyncio.Event()
        self._last_duration = 0.0

    def start(self) -> None:
        """Start listening for hotkey."""
        if self._running:
            return

        self._running = True
        self._listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        self._listener.start()
        logger.info(f"Hotkey listener started: {self.config.key}")

    def stop(self) -> None:
        """Stop listening for hotkey."""
        self._running = False
        if self._listener:
            self._listener.stop()
            self._listener = None
        logger.info("Hotkey listener stopped")

    def _parse_hotkey(self, key_str: str) -> set:
        """Parse hotkey string into set of pynput keys."""
        keys = set()
        parts = key_str.lower().split("+")

        for part in parts:
            part = part.strip()
            if part == "ctrl":
                keys.add(keyboard.Key.ctrl_l)
                keys.add(keyboard.Key.ctrl_r)
            elif part == "alt":
                keys.add(keyboard.Key.alt_l)
                keys.add(keyboard.Key.alt_r)
            elif part == "shift":
                keys.add(keyboard.Key.shift_l)
                keys.add(keyboard.Key.shift_r)
            elif part == "win" or part == "cmd" or part == "super":
                keys.add(keyboard.Key.cmd_l)
                keys.add(keyboard.Key.cmd_r)
            elif part == "space":
                keys.add(keyboard.Key.space)
            elif len(part) == 1:
                keys.add(keyboard.KeyCode.from_char(part))
            else:
                # Try to get key by name
                try:
                    keys.add(getattr(keyboard.Key, part))
                except AttributeError:
                    logger.warning(f"Unknown key: {part}")

        return keys

    def _on_key_press(self, key) -> None:
        """Handle key press."""
        if not self._running:
            return

        hotkey_keys = self._parse_hotkey(self.config.key)

        # Check if this key is part of our hotkey
        if key in hotkey_keys:
            current_time = time.time()

            # Check if all required keys are pressed
            # For simplicity, we trigger on the last key of the combination
            if key == list(hotkey_keys)[-1] or len(hotkey_keys) == 1:
                if self._pressed_time is None:
                    self._pressed_time = current_time
                    logger.debug("Hotkey pressed")
                    # Schedule the async callback
                    asyncio.run_coroutine_threadsafe(self.on_press(), asyncio.get_event_loop())

    def _on_key_release(self, key) -> None:
        """Handle key release."""
        if not self._running:
            return

        hotkey_keys = self._parse_hotkey(self.config.key)

        if key in hotkey_keys and self._pressed_time is not None:
            current_time = time.time()
            duration = current_time - self._pressed_time
            self._pressed_time = None
            self._last_duration = duration

            logger.debug(f"Hotkey released after {duration:.2f}s")

            # Check minimum hold duration
            if duration >= self.config.hold_duration:
                asyncio.run_coroutine_threadsafe(self.on_release(duration), asyncio.get_event_loop())
            else:
                logger.debug(f"Hold too short ({duration:.2f}s < {self.config.hold_duration}s), ignoring")

    async def wait_for_press(self) -> float:
        """Wait for hotkey press and release, return hold duration."""
        self._press_event.clear()
        self._release_event.clear()

        await self._press_event.wait()
        await self._release_event.wait()

        return self._last_duration


class AsyncHotkeyListener:
    """Async-friendly hotkey listener using pynput in a thread."""

    def __init__(self, config: HotkeyConfig):
        self.config = config
        self._listener: Optional[keyboard.Listener] = None
        self._pressed_time: Optional[float] = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def start(self, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
        """Start the hotkey listener."""
        if self._running:
            return

        self._loop = loop or asyncio.get_event_loop()
        self._running = True

        hotkey_keys = self._parse_hotkey(self.config.key)

        def on_press(key):
            if not self._running:
                return

            if key in hotkey_keys:
                # Check if this completes the hotkey combination
                # For simplicity, trigger on space (last key typically)
                if key == keyboard.Key.space or len(hotkey_keys) == 1:
                    self._pressed_time = time.time()
                    self._queue.put_nowait(("press", time.time()))

        def on_release(key):
            if not self._running:
                return

            if key in hotkey_keys and self._pressed_time is not None:
                current_time = time.time()
                duration = current_time - self._pressed_time
                self._pressed_time = None
                self._queue.put_nowait(("release", duration))

        self._listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._listener.start()
        logger.info(f"Async hotkey listener started: {self.config.key}")

    def stop(self) -> None:
        """Stop the hotkey listener."""
        self._running = False
        if self._listener:
            self._listener.stop()
            self._listener = None
        logger.info("Async hotkey listener stopped")

    def _parse_hotkey(self, key_str: str) -> set:
        """Parse hotkey string into set of pynput keys."""
        keys = set()
        parts = key_str.lower().split("+")

        for part in parts:
            part = part.strip()
            if part == "ctrl":
                keys.add(keyboard.Key.ctrl_l)
                keys.add(keyboard.Key.ctrl_r)
            elif part == "alt":
                keys.add(keyboard.Key.alt_l)
                keys.add(keyboard.Key.alt_r)
            elif part == "shift":
                keys.add(keyboard.Key.shift_l)
                keys.add(keyboard.Key.shift_r)
            elif part == "win" or part == "cmd" or part == "super":
                keys.add(keyboard.Key.cmd_l)
                keys.add(keyboard.Key.cmd_r)
            elif part == "space":
                keys.add(keyboard.Key.space)
            elif len(part) == 1:
                keys.add(keyboard.KeyCode.from_char(part))
            else:
                try:
                    keys.add(getattr(keyboard.Key, part))
                except AttributeError:
                    logger.warning(f"Unknown key: {part}")

        return keys

    async def wait_for_activation(self) -> float:
        """
        Wait for hotkey press and release.

        Returns:
            Hold duration in seconds
        """
        while self._running:
            event_type, data = await self._queue.get()

            if event_type == "press":
                # Wait for release
                event_type, data = await self._queue.get()
                if event_type == "release":
                    duration = data
                    if duration >= self.config.hold_duration:
                        return duration
                    else:
                        logger.debug(f"Hold too short ({duration:.2f}s), continuing to listen")

            # If we get here, it was too short or unexpected, continue loop

        raise RuntimeError("Hotkey listener stopped")


# Simple function-based interface for easy use
class PushToTalk:
    """Simple push-to-talk handler."""

    def __init__(self, config: HotkeyConfig):
        self.config = config
        self._listener: Optional[keyboard.Listener] = None
        self._pressed_time: Optional[float] = None
        self._callback: Optional[Callable[[float], None]] = None
        self._running = False

    def set_callback(self, callback: Callable[[float], None]) -> None:
        """Set callback to call on release with duration."""
        self._callback = callback

    def start(self) -> None:
        """Start listening."""
        if self._running:
            return

        self._running = True
        hotkey_keys = self._parse_hotkey(self.config.key)

        def on_press(key):
            if key in hotkey_keys and self._pressed_time is None:
                self._pressed_time = time.time()

        def on_release(key):
            if key in hotkey_keys and self._pressed_time is not None:
                duration = time.time() - self._pressed_time
                self._pressed_time = None

                if duration >= self.config.hold_duration and self._callback:
                    self._callback(duration)

        self._listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._listener.start()
        logger.info(f"Push-to-talk started: {self.config.key} (hold {self.config.hold_duration}s)")

    def stop(self) -> None:
        """Stop listening."""
        self._running = False
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _parse_hotkey(self, key_str: str) -> set:
        """Parse hotkey string into set of pynput keys."""
        keys = set()
        parts = key_str.lower().split("+")

        for part in parts:
            part = part.strip()
            if part == "ctrl":
                keys.add(keyboard.Key.ctrl_l)
                keys.add(keyboard.Key.ctrl_r)
            elif part == "alt":
                keys.add(keyboard.Key.alt_l)
                keys.add(keyboard.Key.alt_r)
            elif part == "shift":
                keys.add(keyboard.Key.shift_l)
                keys.add(keyboard.Key.shift_r)
            elif part == "win" or part == "cmd" or part == "super":
                keys.add(keyboard.Key.cmd_l)
                keys.add(keyboard.Key.cmd_r)
            elif part == "space":
                keys.add(keyboard.Key.space)
            elif len(part) == 1:
                keys.add(keyboard.KeyCode.from_char(part))
            else:
                try:
                    keys.add(getattr(keyboard.Key, part))
                except AttributeError:
                    logger.warning(f"Unknown key: {part}")

        return keys