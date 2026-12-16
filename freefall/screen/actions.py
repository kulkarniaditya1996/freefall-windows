"""
Action execution module for Windows Freefall.

Provides high-level action execution using UI Automation and pyautogui fallback.
"""

import logging
import time
from dataclasses import dataclass
from typing import Optional, List, Tuple, Any
from enum import Enum

import pyautogui
from freefall.config import ScreenConfig
from freefall.screen.uia import UIAutomation, UIElement, get_uia
from freefall.utils.logger import get_logger

logger = get_logger(__name__)

# Configure pyautogui
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.01


class ActionType(Enum):
    """Types of actions that can be executed."""
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    TYPE = "type"
    PRESS = "press"
    HOTKEY = "hotkey"
    SCROLL = "scroll"
    DRAG = "drag"
    MOVE = "move"
    WAIT = "wait"
    FOCUS_WINDOW = "focus_window"
    OPEN_APP = "open_app"


@dataclass
class Action:
    """Represents an action to execute."""
    type: ActionType
    target: Optional[str] = None  # Element description, coordinates, or key
    params: dict = None

    def __post_init__(self):
        if self.params is None:
            self.params = {}


@dataclass
class ActionResult:
    """Result of an action execution."""
    success: bool
    action: Action
    message: str = ""
    element: Optional[UIElement] = None
    duration: float = 0.0


class ActionExecutor:
    """Executes actions using UI Automation with pyautogui fallback."""

    def __init__(self, config: ScreenConfig):
        self.config = config
        self.uia = get_uia(config)
        self._use_fallback = config.target_app is not None  # Background mode uses UIA injection

    def execute(self, action: Action) -> ActionResult:
        """Execute a single action."""
        start_time = time.time()

        try:
            if action.type == ActionType.CLICK:
                result = self._click(action)
            elif action.type == ActionType.DOUBLE_CLICK:
                result = self._double_click(action)
            elif action.type == ActionType.RIGHT_CLICK:
                result = self._right_click(action)
            elif action.type == ActionType.TYPE:
                result = self._type(action)
            elif action.type == ActionType.PRESS:
                result = self._press(action)
            elif action.type == ActionType.HOTKEY:
                result = self._hotkey(action)
            elif action.type == ActionType.SCROLL:
                result = self._scroll(action)
            elif action.type == ActionType.DRAG:
                result = self._drag(action)
            elif action.type == ActionType.MOVE:
                result = self._move(action)
            elif action.type == ActionType.WAIT:
                result = self._wait(action)
            elif action.type == ActionType.FOCUS_WINDOW:
                result = self._focus_window(action)
            elif action.type == ActionType.OPEN_APP:
                result = self._open_app(action)
            else:
                result = ActionResult(
                    success=False,
                    action=action,
                    message=f"Unknown action type: {action.type}",
                )
        except Exception as e:
            logger.error(f"Action execution failed: {e}")
            result = ActionResult(
                success=False,
                action=action,
                message=f"Exception: {str(e)}",
            )

        result.duration = time.time() - start_time
        return result

    def execute_batch(self, actions: List[Action]) -> List[ActionResult]:
        """Execute multiple actions in sequence."""
        results = []
        for action in actions:
            result = self.execute(action)
            results.append(result)
            if not result.success:
                logger.warning(f"Action failed, stopping batch: {result.message}")
                break
        return results

    def _find_target_element(self, action: Action) -> Optional[UIElement]:
        """Find element based on action target description."""
        if not action.target:
            return None

        # Try to parse as coordinates
        if "," in action.target and all(c.isdigit() or c in ".-," for c in action.target):
            try:
                x, y = map(int, action.target.split(","))
                return self.uia.get_element_at_point(x, y)
            except ValueError:
                pass

        # Search by name, control type, automation_id
        elements = self.uia.find_element(
            name=action.target,
            control_type=action.params.get("control_type", ""),
            automation_id=action.params.get("automation_id", ""),
        )

        if elements:
            # Filter by additional criteria
            for elem in elements:
                if self._element_matches(elem, action.params):
                    return elem
            return elements[0]

        return None

    def _element_matches(self, element: UIElement, params: dict) -> bool:
        """Check if element matches additional criteria."""
        if "class_name" in params:
            if params["class_name"].lower() not in element.class_name.lower():
                return False
        if "enabled_only" in params and params["enabled_only"]:
            if not element.is_enabled:
                return False
        if "visible_only" in params and params["visible_only"]:
            if not element.is_visible:
                return False
        return True

    def _click(self, action: Action) -> ActionResult:
        """Click on element or coordinates."""
        element = self._find_target_element(action)

        if element:
            success = self.uia.click(element)
            return ActionResult(
                success=success,
                action=action,
                message=f"Clicked element: {element.name}" if success else "Click failed",
                element=element,
            )
        else:
            # Fallback to pyautogui coordinates
            x, y = self._parse_coordinates(action.target)
            if x is not None:
                pyautogui.click(x, y)
                return ActionResult(
                    success=True,
                    action=action,
                    message=f"Clicked at ({x}, {y})",
                )
            return ActionResult(
                success=False,
                action=action,
                message="No target found for click",
            )

    def _double_click(self, action: Action) -> ActionResult:
        """Double-click on element or coordinates."""
        element = self._find_target_element(action)

        if element:
            success = self.uia.click(element, button="double")
            return ActionResult(
                success=success,
                action=action,
                message=f"Double-clicked element: {element.name}" if success else "Double-click failed",
                element=element,
            )
        else:
            x, y = self._parse_coordinates(action.target)
            if x is not None:
                pyautogui.doubleClick(x, y)
                return ActionResult(
                    success=True,
                    action=action,
                    message=f"Double-clicked at ({x}, {y})",
                )
            return ActionResult(
                success=False,
                action=action,
                message="No target found for double-click",
            )

    def _right_click(self, action: Action) -> ActionResult:
        """Right-click on element or coordinates."""
        element = self._find_target_element(action)

        if element:
            success = self.uia.click(element, button="right")
            return ActionResult(
                success=success,
                action=action,
                message=f"Right-clicked element: {element.name}" if success else "Right-click failed",
                element=element,
            )
        else:
            x, y = self._parse_coordinates(action.target)
            if x is not None:
                pyautogui.rightClick(x, y)
                return ActionResult(
                    success=True,
                    action=action,
                    message=f"Right-clicked at ({x}, {y})",
                )
            return ActionResult(
                success=False,
                action=action,
                message="No target found for right-click",
            )

    def _type(self, action: Action) -> ActionResult:
        """Type text into element or focused window."""
        text = action.params.get("text", action.target or "")
        clear_first = action.params.get("clear_first", True)

        element = self._find_target_element(action)

        if element:
            success = self.uia.type_text(element, text, clear_first)
            return ActionResult(
                success=success,
                action=action,
                message=f"Typed into element: {element.name}" if success else "Type failed",
                element=element,
            )
        else:
            # Type into currently focused element
            pyautogui.write(text, interval=0.01)
            return ActionResult(
                success=True,
                action=action,
                message=f"Typed text ({len(text)} chars)",
            )

    def _press(self, action: Action) -> ActionResult:
        """Press a key or key combination."""
        key = action.target or action.params.get("key", "")

        if not key:
            return ActionResult(
                success=False,
                action=action,
                message="No key specified for press",
            )

        # Handle special keys
        key = key.lower().replace(" ", "")

        try:
            pyautogui.press(key)
            return ActionResult(
                success=True,
                action=action,
                message=f"Pressed key: {key}",
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"Failed to press key: {e}",
            )

    def _hotkey(self, action: Action) -> ActionResult:
        """Press a hotkey combination (e.g., ctrl+c)."""
        keys = action.target or action.params.get("keys", "")

        if not keys:
            return ActionResult(
                success=False,
                action=action,
                message="No keys specified for hotkey",
            )

        # Parse keys (e.g., "ctrl+c" -> ["ctrl", "c"])
        key_list = [k.strip() for k in keys.split("+")]

        try:
            pyautogui.hotkey(*key_list)
            return ActionResult(
                success=True,
                action=action,
                message=f"Pressed hotkey: {'+'.join(key_list)}",
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"Failed to press hotkey: {e}",
            )

    def _scroll(self, action: Action) -> ActionResult:
        """Scroll element or window."""
        direction = action.params.get("direction", "down")
        amount = action.params.get("amount", 3)
        clicks = action.params.get("clicks", amount)

        element = self._find_target_element(action)

        if element:
            success = self.uia.scroll(element, direction, amount)
            return ActionResult(
                success=success,
                action=action,
                message=f"Scrolled {direction} on element: {element.name}" if success else "Scroll failed",
                element=element,
            )
        else:
            # Scroll at current mouse position or center of screen
            x, y = pyautogui.position()
            if direction == "up":
                pyautogui.scroll(clicks, x=x, y=y)
            elif direction == "down":
                pyautogui.scroll(-clicks, x=x, y=y)
            elif direction == "left":
                pyautogui.hscroll(-clicks)
            elif direction == "right":
                pyautogui.hscroll(clicks)

            return ActionResult(
                success=True,
                action=action,
                message=f"Scrolled {direction} {clicks} clicks",
            )

    def _drag(self, action: Action) -> ActionResult:
        """Drag from one point to another."""
        start = action.params.get("start", action.target)
        end = action.params.get("end", "")
        duration = action.params.get("duration", 0.5)

        start_x, start_y = self._parse_coordinates(start)
        end_x, end_y = self._parse_coordinates(end)

        if start_x is None or end_x is None:
            return ActionResult(
                success=False,
                action=action,
                message="Invalid coordinates for drag",
            )

        try:
            pyautogui.moveTo(start_x, start_y)
            pyautogui.dragTo(end_x, end_y, duration=duration, button="left")
            return ActionResult(
                success=True,
                action=action,
                message=f"Dragged from ({start_x}, {start_y}) to ({end_x}, {end_y})",
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"Drag failed: {e}",
            )

    def _move(self, action: Action) -> ActionResult:
        """Move mouse to position."""
        x, y = self._parse_coordinates(action.target)
        duration = action.params.get("duration", 0.1)

        if x is None:
            return ActionResult(
                success=False,
                action=action,
                message="Invalid coordinates for move",
            )

        try:
            pyautogui.moveTo(x, y, duration=duration)
            return ActionResult(
                success=True,
                action=action,
                message=f"Moved to ({x}, {y})",
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"Move failed: {e}",
            )

    def _wait(self, action: Action) -> ActionResult:
        """Wait for specified duration."""
        duration = action.params.get("duration", 1.0)
        time.sleep(duration)
        return ActionResult(
            success=True,
            action=action,
            message=f"Waited {duration}s",
        )

    def _focus_window(self, action: Action) -> ActionResult:
        """Focus a window by name."""
        window_name = action.target or action.params.get("name", "")

        if not window_name:
            return ActionResult(
                success=False,
                action=action,
                message="No window name specified",
            )

        windows = self.uia.find_window(name=window_name)

        if windows:
            success = self.uia.set_foreground(windows[0])
            return ActionResult(
                success=success,
                action=action,
                message=f"Focused window: {windows[0].name}" if success else "Focus failed",
                element=windows[0],
            )
        else:
            return ActionResult(
                success=False,
                action=action,
                message=f"Window not found: {window_name}",
            )

    def _open_app(self, action: Action) -> ActionResult:
        """Open an application."""
        app_name = action.target or action.params.get("name", "")
        path = action.params.get("path", "")

        if not app_name and not path:
            return ActionResult(
                success=False,
                action=action,
                message="No app name or path specified",
            )

        try:
            import subprocess
            import os

            if path and os.path.exists(path):
                subprocess.Popen(path)
            else:
                # Try to start via Windows start command
                subprocess.Popen(["start", "", app_name], shell=True)

            # Wait a bit for app to start
            time.sleep(1.0)

            return ActionResult(
                success=True,
                action=action,
                message=f"Opened app: {app_name or path}",
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"Failed to open app: {e}",
            )

    def _parse_coordinates(self, coord_str: str) -> Tuple[Optional[int], Optional[int]]:
        """Parse coordinate string 'x,y' or 'x y'."""
        if not coord_str:
            return None, None

        # Try comma-separated
        if "," in coord_str:
            parts = coord_str.split(",")
        else:
            parts = coord_str.split()

        if len(parts) >= 2:
            try:
                x = int(float(parts[0].strip()))
                y = int(float(parts[1].strip()))
                return x, y
            except ValueError:
                pass

        return None, None


# Convenience functions for common actions
def click(target: str, **params) -> ActionResult:
    """Click on element."""
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.CLICK, target, params))


def type_text(text: str, target: str = "", **params) -> ActionResult:
    """Type text into element."""
    params["text"] = text
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.TYPE, target, params))


def press(key: str, **params) -> ActionResult:
    """Press a key."""
    params["key"] = key
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.PRESS, key, params))


def hotkey(keys: str, **params) -> ActionResult:
    """Press a hotkey combination."""
    params["keys"] = keys
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.HOTKEY, keys, params))


def scroll(direction: str = "down", amount: int = 3, target: str = "", **params) -> ActionResult:
    """Scroll element or window."""
    params["direction"] = direction
    params["amount"] = amount
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.SCROLL, target, params))


def open_app(name: str, **params) -> ActionResult:
    """Open an application."""
    executor = ActionExecutor(ScreenConfig())
    return executor.execute(Action(ActionType.OPEN_APP, name, params))