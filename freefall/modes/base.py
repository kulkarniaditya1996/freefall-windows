"""
Base mode class for Windows Freefall modes.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from enum import Enum

from freefall.llm.base import Message, MessageRole, CompletionResult, SCREEN_TOOLS
from freefall.screen.actions import ActionExecutor, Action, ActionResult, ActionType
from freefall.screen.uia import UIElement, get_uia
from freefall.config import ModeConfig, ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class ModeType(Enum):
    """Available modes."""
    DRYRUN = "dryrun"
    BACKGROUND = "background"
    DRIVE = "drive"
    GUIDE = "guide"


@dataclass
class ModeContext:
    """Context passed to modes during execution."""
    user_request: str
    screen_elements: List[UIElement]
    screenshot_base64: Optional[str] = None
    active_window: Optional[UIElement] = None
    conversation_history: List[Message] = None
    mode_config: ModeConfig = None

    def __post_init__(self):
        if self.conversation_history is None:
            self.conversation_history = []


@dataclass
class ModeResult:
    """Result of mode execution."""
    success: bool
    actions_executed: List[ActionResult]
    final_response: str = ""
    error: Optional[str] = None


class BaseMode(ABC):
    """Base class for all execution modes."""

    def __init__(self, config: ModeConfig, screen_config: ScreenConfig, llm_provider):
        self.config = config
        self.screen_config = screen_config
        self.llm = llm_provider
        self.executor = ActionExecutor(screen_config)
        self.uia = get_uia(screen_config)
        self._running = False

    @property
    @abstractmethod
    def mode_type(self) -> ModeType:
        """Return the mode type."""
        pass

    @abstractmethod
    async def execute(self, context: ModeContext) -> ModeResult:
        """Execute the mode with given context."""
        pass

    def _build_system_prompt(self) -> str:
        """Build the system prompt for this mode."""
        base_prompt = """You are a Windows screen automation agent. You can see the screen and control the computer through UI Automation.

Available actions:
- click(target, button="left") - Click on an element by name or coordinates
- type(target, text, clear_first=true) - Type text into an element
- press(key) - Press a key (enter, tab, escape, etc.)
- hotkey(keys) - Press a hotkey combination (ctrl+c, alt+tab, etc.)
- scroll(target, direction="down", amount=3) - Scroll an element
- focus_window(name) - Focus a window by name
- open_app(name, path) - Open an application
- wait(duration) - Wait for specified seconds

Always respond with the appropriate tool calls to accomplish the user's request."""

        return base_prompt

    def _get_screen_context(self, target_app: Optional[str] = None) -> tuple[List[UIElement], Optional[UIElement]]:
        """Get current screen context (elements and active window)."""
        active_window = self.uia.get_foreground_window()

        if target_app and active_window:
            # Check if active window matches target
            if target_app.lower() not in (active_window.name or "").lower():
                # Try to find target window
                windows = self.uia.find_window(name=target_app)
                if windows:
                    active_window = windows[0]

        # Get clickable elements from active window or desktop
        root = active_window if active_window else None
        elements = self.uia.find_clickable(root)

        # Limit elements to avoid token overflow
        max_elements = 50
        if len(elements) > max_elements:
            elements = elements[:max_elements]

        return elements, active_window

    def _format_elements_for_prompt(self, elements: List[UIElement]) -> str:
        """Format UI elements for LLM prompt."""
        lines = ["Current screen elements:"]
        for i, elem in enumerate(elements):
            rect = elem.bounding_rect
            lines.append(
                f"  {i}. [{elem.control_type}] '{elem.name}' "
                f"at ({rect[0]}, {rect[1]}) size {elem.width}x{elem.height} "
                f"{'enabled' if elem.is_enabled else 'disabled'}"
            )
        return "\n".join(lines)

    def _parse_llm_response(self, result: CompletionResult) -> List[Action]:
        """Parse LLM response into actions."""
        actions = []

        for tool_call in result.tool_calls:
            action = self._tool_call_to_action(tool_call)
            if action:
                actions.append(action)

        return actions

    def _tool_call_to_action(self, tool_call) -> Optional[Action]:
        """Convert tool call to Action."""
        name = tool_call.name
        args = tool_call.arguments

        try:
            if name == "click":
                return Action(
                    ActionType.CLICK,
                    target=args.get("target", ""),
                    params={"button": args.get("button", "left")}
                )
            elif name == "type":
                return Action(
                    ActionType.TYPE,
                    target=args.get("target", ""),
                    params={
                        "text": args.get("text", ""),
                        "clear_first": args.get("clear_first", True),
                    }
                )
            elif name == "press":
                return Action(
                    ActionType.PRESS,
                    target=args.get("key", ""),
                    params={"key": args.get("key", "")}
                )
            elif name == "hotkey":
                return Action(
                    ActionType.HOTKEY,
                    target=args.get("keys", ""),
                    params={"keys": args.get("keys", "")}
                )
            elif name == "scroll":
                return Action(
                    ActionType.SCROLL,
                    target=args.get("target", ""),
                    params={
                        "direction": args.get("direction", "down"),
                        "amount": args.get("amount", 3),
                    }
                )
            elif name == "focus_window":
                return Action(
                    ActionType.FOCUS_WINDOW,
                    target=args.get("name", ""),
                    params={"name": args.get("name", "")}
                )
            elif name == "open_app":
                return Action(
                    ActionType.OPEN_APP,
                    target=args.get("name", ""),
                    params={"name": args.get("name", ""), "path": args.get("path", "")}
                )
            elif name == "wait":
                return Action(
                    ActionType.WAIT,
                    target="",
                    params={"duration": args.get("duration", 1.0)}
                )
        except Exception as e:
            logger.warning(f"Failed to parse tool call {name}: {e}")

        return None

    def stop(self) -> None:
        """Stop the mode execution."""
        self._running = False