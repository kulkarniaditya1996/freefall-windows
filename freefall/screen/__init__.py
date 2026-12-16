"""
Screen control package for Windows Freefall.
"""

from freefall.screen.uia import (
    UIAutomation,
    UIElement,
    ControlType,
    get_uia,
)
from freefall.screen.capture import (
    ScreenCapture,
    Screenshot,
    get_capture,
)
from freefall.screen.actions import (
    ActionExecutor,
    Action,
    ActionResult,
    ActionType,
    click,
    type_text,
    press,
    hotkey,
    scroll,
    open_app,
)

__all__ = [
    "UIAutomation",
    "UIElement",
    "ControlType",
    "get_uia",
    "ScreenCapture",
    "Screenshot",
    "get_capture",
    "ActionExecutor",
    "Action",
    "ActionResult",
    "ActionType",
    "click",
    "type_text",
    "press",
    "hotkey",
    "scroll",
    "open_app",
]