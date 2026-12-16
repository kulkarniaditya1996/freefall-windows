"""
MCP (Model Context Protocol) server for Windows Freefall.

Allows Claude Code, Codex, Cursor to observe screen and run tasks.
Uses MCP Python SDK 2.x API with MCPServer for proper tool registration.
"""

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional
from dataclasses import dataclass

from mcp.server import MCPServer
from mcp.types import (
    Tool,
    TextContent,
    Resource,
    ReadResourceResult,
    CallToolResult,
    ListToolsResult,
    ListResourcesResult,
)

from freefall.config import MCPConfig, load_config
from freefall.screen.uia import get_uia, UIElement
from freefall.screen.capture import get_capture, Screenshot
from freefall.screen.actions import ActionExecutor, Action, ActionType, ActionResult
from freefall.llm import create_provider, get_available_providers
from freefall.modes import create_mode, ModeType, ModeContext
from freefall.memory import get_memory_store
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class MCPContext:
    """Context for MCP operations."""
    config: MCPConfig
    session_id: str = "mcp-session"


class FreefallMCPServer:
    """MCP server for Freefall Windows automation."""

    def __init__(self, config: MCPConfig):
        self.config = config
        self.server = MCPServer("freefall-windows")
        self.context = MCPContext(config)
        self._setup_tools()
        self._setup_resources()

    def _setup_tools(self) -> None:
        """Register MCP tools."""

        # get_screen tool
        @self.server.tool(
            name="get_screen",
            description="Get current screen state (UI elements and optional screenshot)",
        )
        async def get_screen(include_screenshot: bool = True, target_app: Optional[str] = None) -> str:
            return await self._get_screen_data(include_screenshot, target_app)

        # click tool
        @self.server.tool(
            name="click",
            description="Click on a UI element",
        )
        async def click(target: str, button: str = "left") -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.CLICK, target, {"button": button})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # type tool
        @self.server.tool(
            name="type",
            description="Type text into an element",
        )
        async def type_text(target: str, text: str, clear_first: bool = True) -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.TYPE, target, {"text": text, "clear_first": clear_first})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # press tool
        @self.server.tool(
            name="press",
            description="Press a key",
        )
        async def press(key: str) -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.PRESS, key, {"key": key})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # hotkey tool
        @self.server.tool(
            name="hotkey",
            description="Press a hotkey combination",
        )
        async def hotkey(keys: str) -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.HOTKEY, keys, {"keys": keys})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # scroll tool
        @self.server.tool(
            name="scroll",
            description="Scroll an element or window",
        )
        async def scroll(target: str = "", direction: str = "down", amount: int = 3) -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.SCROLL, target, {"direction": direction, "amount": amount})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # focus_window tool
        @self.server.tool(
            name="focus_window",
            description="Focus a window by name",
        )
        async def focus_window(name: str) -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.FOCUS_WINDOW, name, {"name": name})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # open_app tool
        @self.server.tool(
            name="open_app",
            description="Open an application",
        )
        async def open_app(name: str, path: str = "") -> str:
            executor = ActionExecutor(load_config().screen)
            action = Action(ActionType.OPEN_APP, name, {"name": name, "path": path})
            result = executor.execute(action)
            return json.dumps({"success": result.success, "message": result.message})

        # run_task tool
        @self.server.tool(
            name="run_task",
            description="Run a high-level task using the AI agent",
        )
        async def run_task(task: str, mode: str = "drive", llm_provider: Optional[str] = None) -> str:
            return await self._run_task(task, mode, llm_provider)

        # list_windows tool
        @self.server.tool(
            name="list_windows",
            description="List all open windows",
        )
        async def list_windows() -> str:
            return await self._list_windows()

        # get_element_tree tool
        @self.server.tool(
            name="get_element_tree",
            description="Get UI element tree for a window",
        )
        async def get_element_tree(window_name: Optional[str] = None, max_depth: int = 3) -> str:
            return await self._get_element_tree(window_name, max_depth)

    def _setup_resources(self) -> None:
        """Register MCP resources."""

        @self.server.resource(
            uri="freefall://screen/current",
            name="Current Screen",
            description="Current screen state with UI elements",
            mime_type="application/json",
        )
        async def screen_resource() -> str:
            return await self._get_screen_data()

        @self.server.resource(
            uri="freefall://windows/list",
            name="Open Windows",
            description="List of all open windows",
            mime_type="application/json",
        )
        async def windows_resource() -> str:
            return await self._list_windows()

        @self.server.resource(
            uri="freefall://config",
            name="Configuration",
            description="Current Freefall configuration",
            mime_type="application/json",
        )
        async def config_resource() -> str:
            return json.dumps(self._get_config_summary(), indent=2)

    async def _get_screen_data(self, include_screenshot: bool = True, target_app: Optional[str] = None) -> str:
        """Get current screen state."""
        uia = get_uia()
        capture = get_capture()

        # Get foreground window or target app
        if target_app:
            windows = uia.find_window(name=target_app)
            active_window = windows[0] if windows else uia.get_foreground_window()
        else:
            active_window = uia.get_foreground_window()

        # Get clickable elements
        elements = uia.find_clickable(active_window)

        # Limit elements
        if len(elements) > 100:
            elements = elements[:100]

        elements_data = [elem.to_dict() for elem in elements]

        result = {
            "active_window": active_window.to_dict() if active_window else None,
            "elements": elements_data,
            "element_count": len(elements_data),
        }

        if include_screenshot:
            try:
                screenshot = capture.capture_window(active_window.bounding_rect) if active_window else capture.capture_all()
                result["screenshot_base64"] = screenshot.to_base64()
            except Exception as e:
                logger.warning(f"Screenshot failed: {e}")
                result["screenshot_error"] = str(e)

        return json.dumps(result, indent=2)

    async def _list_windows(self) -> str:
        """List all open windows."""
        uia = get_uia()
        windows = uia.find_window()

        windows_data = [w.to_dict() for w in windows[:50]]

        return json.dumps({"windows": windows_data, "count": len(windows_data)}, indent=2)

    async def _get_element_tree(self, window_name: Optional[str], max_depth: int) -> str:
        """Get UI element tree for a window."""
        uia = get_uia()

        root = None
        if window_name:
            windows = uia.find_window(name=window_name)
            if windows:
                root = windows[0]

        tree = uia.get_tree(root, max_depth)

        def serialize_element(elem: UIElement) -> dict:
            return {
                **elem.to_dict(),
                "children": [serialize_element(c) for c in elem.children],
            }

        return json.dumps(serialize_element(tree), indent=2)

    async def _run_task(self, task: str, mode: str, llm_provider: Optional[str]) -> str:
        """Run a high-level task using the AI agent."""
        # Load config
        config = load_config()

        # Override LLM provider if specified
        if llm_provider and llm_provider in config.llm:
            config.active_llm = llm_provider

        # Get LLM provider
        providers = get_available_providers(config)
        if config.active_llm not in providers:
            return json.dumps({"error": f"LLM provider {config.active_llm} not available"})

        llm = providers[config.active_llm]

        # Create mode
        mode_type = ModeType(mode.upper())
        mode_config = config.mode
        screen_config = config.screen

        mode_instance = create_mode(mode_type, mode_config, screen_config, llm)

        # Get screen context
        elements, active_window = mode_instance._get_screen_context(screen_config.target_app)

        # Create context
        context = ModeContext(
            user_request=task,
            screen_elements=elements,
            active_window=active_window,
            mode_config=mode_config,
        )

        # Execute
        result = await mode_instance.execute(context)

        return json.dumps({
            "success": result.success,
            "actions_executed": len(result.actions_executed),
            "final_response": result.final_response,
            "error": result.error,
        }, indent=2)

    def _get_config_summary(self) -> dict:
        """Get configuration summary (without secrets)."""
        config = load_config()
        return {
            "active_llm": config.active_llm,
            "llm_providers": {k: {"enabled": v.enabled, "model": v.model} for k, v in config.llm.items()},
            "stt": {"provider": config.stt.provider, "model": config.stt.model},
            "tts": {"provider": config.tts.provider},
            "hotkey": config.hotkey.key,
            "screen": {"backend": config.screen.backend},
            "mode": {"default": config.mode.default},
            "safety": {"enabled": config.safety.enabled},
            "mcp": {"enabled": config.mcp.enabled},
        }

    async def run(self) -> None:
        """Run the MCP server."""
        if self.config.transport == "stdio":
            await self.server.run_stdio_async()
        else:
            # SSE transport would be implemented here
            logger.warning("SSE transport not yet implemented, falling back to stdio")
            await self.server.run_stdio_async()


def create_mcp_server(config: Optional[MCPConfig] = None) -> FreefallMCPServer:
    """Create MCP server instance."""
    if config is None:
        config = load_config().mcp
    return FreefallMCPServer(config)


async def run_mcp_server(config: Optional[MCPConfig] = None) -> None:
    """Run MCP server."""
    server = create_mcp_server(config)
    await server.run()