"""
Drive mode - executes actions for real (mouse/keyboard control).
"""

from typing import List, Optional
from freefall.modes.base import BaseMode, ModeContext, ModeResult, ModeType
from freefall.llm.base import Message, MessageRole, SCREEN_TOOLS
from freefall.screen.actions import ActionResult
from freefall.screen.uia import UIElement
from freefall.config import ModeConfig, ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class DriveMode(BaseMode):
    """Drive mode: executes actions for real using mouse/keyboard."""

    @property
    def mode_type(self) -> ModeType:
        return ModeType.DRIVE

    async def execute(self, context: ModeContext) -> ModeResult:
        """Execute actions for real."""
        logger.info("Running in DRIVE mode - executing actions")

        max_steps = self.config.drive.max_steps if hasattr(self.config, 'drive') else 20
        logger.info(f"max_steps: {max_steps}")
        self._running = True  # Set running flag
        executed_actions = []

        for step in range(max_steps):
            logger.info(f"Step {step + 1}/{max_steps}")
            if not self._running:
                break

            # Get current screen context
            elements, active_window = self._get_screen_context(
                self.screen_config.target_app
            )

            # Build prompt
            system_prompt = self._build_system_prompt() + "\n\nMODE: DRIVE - Execute actions to complete the task."
            elements_prompt = self._format_elements_for_prompt(elements)

            user_prompt = f"""{elements_prompt}

Active window: {active_window.name if active_window else 'Desktop'}

User request: {context.user_request}

Step {step + 1}/{max_steps}: What action should you take next? If task is complete, respond with a final message and no tool calls."""

            messages = [
                Message(MessageRole.SYSTEM, system_prompt),
                Message(MessageRole.USER, user_prompt),
            ]

            # Add conversation history
            for msg in context.conversation_history:
                messages.append(msg)

            # Get action from LLM
            print(">>> Calling LLM...", flush=True)
            try:
                print(">>> About to await llm.complete...", flush=True)
                result = await self.llm.complete(
                    messages=messages,
                    tools=SCREEN_TOOLS,
                    tool_choice="auto",
                    temperature=0.5,
                )
                print(f">>> LLM response: content={repr(result.content)}, tool_calls={result.tool_calls}", flush=True)
            except Exception as e:
                print(f">>> LLM call failed: {e}", flush=True)
                import traceback
                traceback.print_exc()
                return ModeResult(
                    success=False,
                    actions_executed=executed_actions,
                    error=f"LLM error: {e}",
                )
            print(">>> LLM call completed", flush=True)

            # Parse actions
            actions = self._parse_llm_response(result)
            logger.info(f"Parsed actions: {actions}")

            if not actions:
                # No tool calls - check if task is complete
                if result.content and "complete" in result.content.lower():
                    logger.info("Task completed")
                    return ModeResult(
                        success=True,
                        actions_executed=executed_actions,
                        final_response=result.content,
                    )
                # Continue loop for next step
                continue

            # Execute each action
            for action in actions:
                logger.info(f"Executing: {action.type.value} -> {action.target}")

                action_result = self.executor.execute(action)
                executed_actions.append(action_result)

                if not action_result.success:
                    logger.warning(f"Action failed: {action_result.message}")
                    # Could implement retry logic here

            # Add to conversation history
            context.conversation_history.append(
                Message(MessageRole.ASSISTANT, result.content, tool_calls=[
                    {"id": f"call_{i}", "name": a.type.value, "arguments": a.params, "thought_signature": result.tool_calls[i].thought_signature if i < len(result.tool_calls) and result.tool_calls[i].thought_signature else None}
                    for i, a in enumerate(actions)
                ])
            )

            # Add tool results to history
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
            final_response=f"Completed {len(executed_actions)} actions",
        )