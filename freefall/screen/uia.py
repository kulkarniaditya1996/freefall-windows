"""
Windows UI Automation wrapper for Windows Freefall.

Uses the uiautomation library to interact with Windows accessibility tree.
Provides element finding, window management, and action execution.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Optional, List, Tuple, Any
from enum import Enum

import uiautomation as uia
from freefall.config import ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class ControlType(Enum):
    """Common UI Automation control types."""
    BUTTON = "Button"
    TEXT = "Text"
    EDIT = "Edit"
    COMBO_BOX = "ComboBox"
    LIST = "List"
    LIST_ITEM = "ListItem"
    TAB = "Tab"
    TAB_ITEM = "TabItem"
    MENU = "Menu"
    MENU_ITEM = "MenuItem"
    TOOLBAR = "ToolBar"
    STATUSBAR = "StatusBar"
    PROGRESS_BAR = "ProgressBar"
    SLIDER = "Slider"
    SPINNER = "Spinner"
    CHECK_BOX = "CheckBox"
    RADIO_BUTTON = "RadioButton"
    WINDOW = "Window"
    PANE = "Pane"
    GROUP = "Group"
    SCROLL_BAR = "ScrollBar"
    HYPERLINK = "Hyperlink"
    IMAGE = "Image"
    CUSTOM = "Custom"
    DOCUMENT = "Document"


@dataclass
class UIElement:
    """Wrapper for UI Automation element."""
    element: Any  # uia.Control
    name: str = ""
    control_type: str = ""
    class_name: str = ""
    automation_id: str = ""
    bounding_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)  # left, top, right, bottom
    is_enabled: bool = True
    is_visible: bool = True
    is_offscreen: bool = False
    children: List["UIElement"] = field(default_factory=list)
    parent: Optional["UIElement"] = None

    @property
    def center(self) -> Tuple[int, int]:
        """Get center point of element."""
        left, top, right, bottom = self.bounding_rect
        return ((left + right) // 2, (top + bottom) // 2)

    @property
    def width(self) -> int:
        return self.bounding_rect[2] - self.bounding_rect[0]

    @property
    def height(self) -> int:
        return self.bounding_rect[3] - self.bounding_rect[1]

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "control_type": self.control_type,
            "class_name": self.class_name,
            "automation_id": self.automation_id,
            "bounding_rect": self.bounding_rect,
            "center": self.center,
            "is_enabled": self.is_enabled,
            "is_visible": self.is_visible,
            "is_offscreen": self.is_offscreen,
        }


class UIAutomation:
    """Windows UI Automation wrapper."""

    def __init__(self, config: ScreenConfig):
        self.config = config
        self._initialized = False
        self._desktop = None

    def initialize(self) -> None:
        """Initialize UI Automation."""
        if self._initialized:
            return

        try:
            # Set global search timeout
            uia.SetGlobalSearchTimeout(5.0)

            # Get desktop root element
            self._desktop = uia.GetRootControl()

            if self._desktop is None:
                raise RuntimeError("Failed to get desktop root element")

            self._initialized = True
            logger.info("UI Automation initialized")

        except Exception as e:
            logger.error(f"Failed to initialize UI Automation: {e}")
            raise

    def get_desktop(self) -> UIElement:
        """Get the desktop root element."""
        self.initialize()
        return self._wrap_element(self._desktop)

    def get_foreground_window(self) -> Optional[UIElement]:
        """Get the currently foreground window."""
        self.initialize()
        try:
            win = uia.GetForegroundControl()
            if win:
                return self._wrap_element(win)
        except Exception as e:
            logger.warning(f"Failed to get foreground window: {e}")
        return None

    def find_window(self, name: str = "", class_name: str = "") -> List[UIElement]:
        """Find windows by name and/or class name."""
        self.initialize()
        results = []

        def check_window(ctrl):
            if ctrl.ControlType == uia.ControlType.WindowControl:
                match = True
                if name and name.lower() not in (ctrl.Name or "").lower():
                    match = False
                if class_name and class_name.lower() not in (ctrl.ClassName or "").lower():
                    match = False
                if match:
                    results.append(self._wrap_element(ctrl))
            return True

        uia.WalkControl(self._desktop, check_window)
        return results

    def find_element(
        self,
        root: Optional[UIElement] = None,
        name: str = "",
        control_type: str = "",
        automation_id: str = "",
        class_name: str = "",
        max_depth: int = 10,
    ) -> List[UIElement]:
        """Find elements matching criteria."""
        self.initialize()
        results = []

        search_root = root.element if root else self._desktop

        def check_element(ctrl):
            match = True
            if name and name.lower() not in (ctrl.Name or "").lower():
                match = False
            if control_type and ctrl.ControlTypeName != control_type:
                match = False
            if automation_id and ctrl.AutomationId != automation_id:
                match = False
            if class_name and class_name.lower() not in (ctrl.ClassName or "").lower():
                match = False

            if match:
                results.append(self._wrap_element(ctrl))
            return True

        uia.WalkControl(search_root, check_element, maxDepth=max_depth)
        return results

    def find_clickable(self, root: Optional[UIElement] = None) -> List[UIElement]:
        """Find all clickable elements (buttons, links, etc.)."""
        clickable_types = {
            "Button", "Hyperlink", "MenuItem", "ListItem", "TabItem",
            "CheckBox", "RadioButton", "ComboBox", "Spinner"
        }

        results = []
        search_root = root.element if root else self._desktop

        def check_clickable(ctrl):
            if ctrl.ControlTypeName in clickable_types:
                if ctrl.IsEnabled and not ctrl.IsOffscreen:
                    results.append(self._wrap_element(ctrl))
            return True

        uia.WalkControl(search_root, check_clickable, maxDepth=15)
        return results

    def get_element_at_point(self, x: int, y: int) -> Optional[UIElement]:
        """Get element at screen coordinates."""
        self.initialize()
        try:
            ctrl = uia.ControlFromPoint(x, y)
            if ctrl:
                return self._wrap_element(ctrl)
        except Exception as e:
            logger.warning(f"Failed to get element at point ({x}, {y}): {e}")
        return None

    def _wrap_element(self, ctrl: Any) -> UIElement:
        """Wrap a uiautomation control in our UIElement."""
        try:
            rect = ctrl.BoundingRectangle
            bounding_rect = (rect.left, rect.top, rect.right, rect.bottom) if rect else (0, 0, 0, 0)
        except Exception:
            bounding_rect = (0, 0, 0, 0)

        return UIElement(
            element=ctrl,
            name=ctrl.Name or "",
            control_type=ctrl.ControlTypeName or "",
            class_name=ctrl.ClassName or "",
            automation_id=ctrl.AutomationId or "",
            bounding_rect=bounding_rect,
            is_enabled=ctrl.IsEnabled,
            is_visible=not ctrl.IsOffscreen,
            is_offscreen=ctrl.IsOffscreen,
        )

    def get_tree(self, root: Optional[UIElement] = None, max_depth: int = 3) -> UIElement:
        """Get element tree for context."""
        self.initialize()
        search_root = root.element if root else self._desktop
        return self._build_tree(search_root, max_depth)

    def _build_tree(self, ctrl: Any, max_depth: int, current_depth: int = 0) -> UIElement:
        """Recursively build element tree."""
        if current_depth > max_depth:
            return self._wrap_element(ctrl)

        element = self._wrap_element(ctrl)

        try:
            children = ctrl.GetChildren()
            for child in children:
                child_element = self._build_tree(child, max_depth, current_depth + 1)
                child_element.parent = element
                element.children.append(child_element)
        except Exception:
            pass

        return element

    def set_foreground(self, element: UIElement) -> bool:
        """Bring window to foreground."""
        try:
            if element.element.ControlType == uia.ControlType.WindowControl:
                element.element.SetFocus()
                element.element.SetActive()
                return True
        except Exception as e:
            logger.warning(f"Failed to set foreground: {e}")
        return False

    def click(self, element: UIElement, button: str = "left") -> bool:
        """Click on element."""
        try:
            if button == "left":
                element.element.Click()
            elif button == "right":
                element.element.RightClick()
            elif button == "double":
                element.element.DoubleClick()
            return True
        except Exception as e:
            logger.warning(f"Failed to click element: {e}")
            return False

    def type_text(self, element: UIElement, text: str, clear_first: bool = True) -> bool:
        """Type text into element."""
        try:
            # Focus the element first
            element.element.SetFocus()
            time.sleep(0.05)

            if clear_first:
                # Select all and delete
                import uiautomation as uia
                element.element.SendKeys("{Ctrl}a", waitTime=0.05)
                element.element.SendKeys("{Delete}", waitTime=0.05)

            # Type the text
            element.element.SendKeys(text, waitTime=0.01)
            return True
        except Exception as e:
            logger.warning(f"Failed to type text: {e}")
            return False

    def send_keys(self, keys: str) -> bool:
        """Send keystrokes to focused element."""
        try:
            uia.SendKeys(keys)
            return True
        except Exception as e:
            logger.warning(f"Failed to send keys: {e}")
            return False

    def scroll(self, element: UIElement, direction: str = "down", amount: int = 3) -> bool:
        """Scroll element."""
        try:
            pattern = element.element.ScrollPattern
            if pattern:
                if direction == "down":
                    pattern.Scroll(uia.ScrollAmount.NoAmount, uia.ScrollAmount.SmallIncrement)
                elif direction == "up":
                    pattern.Scroll(uia.ScrollAmount.NoAmount, uia.ScrollAmount.SmallDecrement)
                elif direction == "left":
                    pattern.Scroll(uia.ScrollAmount.SmallDecrement, uia.ScrollAmount.NoAmount)
                elif direction == "right":
                    pattern.Scroll(uia.ScrollAmount.SmallIncrement, uia.ScrollAmount.NoAmount)
                return True
        except Exception as e:
            logger.warning(f"Failed to scroll: {e}")
        return False

    def get_text(self, element: UIElement) -> str:
        """Get text content of element."""
        try:
            # Try ValuePattern first (for edit boxes)
            value_pattern = element.element.ValuePattern
            if value_pattern:
                return value_pattern.Value or ""

            # Try TextPattern
            text_pattern = element.element.TextPattern
            if text_pattern:
                return text_pattern.DocumentRange.GetText(-1) or ""

            # Fallback to Name property
            return element.name
        except Exception:
            return element.name

    def wait_for_element(
        self,
        name: str = "",
        control_type: str = "",
        automation_id: str = "",
        timeout: float = 10.0,
        root: Optional[UIElement] = None,
    ) -> Optional[UIElement]:
        """Wait for element to appear."""
        start_time = time.time()

        while time.time() - start_time < timeout:
            elements = self.find_element(
                root=root,
                name=name,
                control_type=control_type,
                automation_id=automation_id,
            )
            if elements:
                return elements[0]
            time.sleep(0.2)

        return None


# Singleton instance
_uia_instance: Optional[UIAutomation] = None


def get_uia(config: Optional[ScreenConfig] = None) -> UIAutomation:
    """Get or create UIAutomation singleton."""
    global _uia_instance
    if _uia_instance is None:
        if config is None:
            from freefall.config import load_config
            config = load_config().screen
        _uia_instance = UIAutomation(config)
    return _uia_instance