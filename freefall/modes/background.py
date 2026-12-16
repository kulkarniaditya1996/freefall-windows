"""
Background mode - executes in target app while user's pointer stays put.
Uses UI Automation injection instead of real mouse/keyboard.
"""

from typing import List, Optional
from freefall.modes.base import BaseMode, ModeContext, ModeResult, ModeType
from freefall.llm.base import Message, MessageRole, SCREEN_TOOLS
from freefall.screen.actions import ActionResult
from freefall.screen.uia import UIElement, get_uia
from freefall.config import ModeConfig, ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class BackgroundMode(BaseMode):
    """Background mode: acts in target app via UI Automation, user's pointer unaffected."""

    @property
    def mode_type(self) -> ModeType:
        return ModeType.BACKGROUND

    def __init__(self, config: ModeConfig, screen_config: ScreenConfig, llm_provider):
        super().__init__(config, screen_config, llm_provider)
        # Use UI Automation for injection (doesn't move real mouse)
        self.uia = get_uia(screen_config)
        self._target_window: Optional[UIElement] = None

    async def execute(self, context: ModeContext) -> ModeResult:
        """Execute actions in target app via UI Automation."""
        logger.info("Running in BACKGROUND mode - UI Automation injection")

        # Find target window
        target_app = self.screen_config.target_app
        if not target_app:
            return ModeResult(
                success=False,
                actions_executed=[],
                error="Background mode requires target_app in screen config",
            )

        windows = self.uia.find_window(name=target_app)
        if not windows:
            return ModeResult(
                success=False,
                actions_executed=[],
                error=f"Target window not found: {target_app}",
            )

        self._target_window = windows[0]
        logger.info(f"Target window: {self._target_window.name}")

        max_steps = 20
        executed_actions = []

        for step in range(max_steps):
            if not self._running:
                break

            # Get elements from target window only
            elements = self.uia.find_clickable(self._target_window)

            # Limit elements
            if len(elements) > 50:
                elements = elements[:50]

            # Build prompt
            system_prompt = self._build_system_prompt() + "\n\nMODE: BACKGROUND - Execute actions in target app via UI Automation. User's mouse/keyboard are free."
            elements_prompt = self._format_elements_for_prompt(elements)

            user_prompt = f"""{elements_prompt}

Target window: {self._target_window.name}

User request: {context.user_request}

Step {step + 1}/{max_steps}: What action should you take next? Use UI Automation actions only."""

            messages = [
                Message(MessageRole.SYSTEM, system_prompt),
                Message(MessageRole.USER, user_prompt),
            ]

            for msg in context.conversation_history:
                messages.append(msg)

            try:
                result = await self.llm.complete(
                    messages=messages,
                    tools=SCREEN_TOOLS,
                    tool_choice="auto",
                    temperature=0.5,
                )
            except Exception as e:
                logger.error(f"LLM call failed: {e}")
                return ModeResult(
                    success=False,
                    actions_executed=executed_actions,
                    error=f"LLM error: {e}",
                )

            actions = self._parse_llm_response(result)

            if not actions:
                if result.content and "complete" in result.content.lower():
                    logger.info("Task completed")
                    return ModeResult(
                        success=True,
                        actions_executed=executed_actions,
                        final_response=result.content,
                    )
                continue

            # Execute via UI Automation (no real mouse movement)
            for action in actions:
                logger.info(f"UIA Executing: {action.type.value} -> {action.target}")

                # Override executor to use UIA only
                action_result = self._execute_uia_action(action)
                executed_actions.append(action_result)

                if not action_result.success:
                    logger.warning(f"Action failed: {action_result.message}")

            # Update conversation history
            context.conversation_history.append(
                Message(MessageRole.ASSISTANT, result.content, tool_calls=[
                    {"id": f"call_{i}", "name": a.type.value, "arguments": a.params}
                    for i, a in enumerate(actions)
                ])
            )

            for action_result in executed_actions[-len(actions):]:
                context.conversation_history.append(
                    Message(
                        MessageRole.TOOL,
                        action_result.message,
                        name=action_result.action.type.value,
                        tool_call_id=f"call_{len(context.conversation_history)}",
                    )
                )

        return ModeResult(
            success=len(executed_actions) > 0,
            actions_executed=executed_actions,
            final_response=f"Completed {len(executed_actions)} UIA actions in background",
        )

    def _execute_uia_action(self, action) -> ActionResult:
        """Execute action using UI Automation only."""
        from freefall.screen.uia import UIElement

        # Find element in target window
        elements = self.uia.find_element(
            root=self._target_window,
            name=action.target,
            control_type=action.params.get("control_type", ""),
            automation_id=action.params.get("automation_id", ""),
        )

        element = elements[0] if elements else None

        if not element:
            return ActionResult(
                success=False,
                action=action,
                message=f"Element not found in target window: {action.target}",
            )

        try:
            if action.type.value == "click":
                button = action.params.get("button", "left")
                success = self.uia.click(element, button=button)
                msg = f"Clicked {element.name}" if success else "Click failed"
                return ActionResult(success=success, action=action, message=msg, element=element)

            elif action.type.value == "type":
                text = action.params.get("text", "")
                clear = action.params.get("clear_first", True)
                success = self.uia.type_text(element, text, clear)
                msg = f"Typed into {element.name}" if success else "Type failed"
                return ActionResult(success=success, action=action, message=msg, element=element)

            elif action.type.value == "scroll":
                direction = action.params.get("direction", "down")
                amount = action.params.get("amount", 3)
                success = self.uia.scroll(element, direction, amount)
                msg = f"Scrolled {direction} on {element.name}" if success else "Scroll failed"
                return ActionResult(success=success, action=action, message=msg, element=element)

            else:
                return ActionResult(
                    success=False,
                    action=action,
                    message=f"Action {action.type.value} not supported in background mode",
                )

        except Exception as e:
            return ActionResult(
                success=False,
                action=action,
                message=f"UIA execution error: {e}",
            )