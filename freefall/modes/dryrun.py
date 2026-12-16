"""
Dry-run mode - plans actions but doesn't execute them.
"""

from typing import List, Optional
from freefall.modes.base import BaseMode, ModeContext, ModeResult, ModeType
from freefall.llm.base import Message, MessageRole, SCREEN_TOOLS
from freefall.screen.uia import UIElement
from freefall.config import ModeConfig, ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class DryRunMode(BaseMode):
    """Dry-run mode: generates plan only, no execution."""

    @property
    def mode_type(self) -> ModeType:
        return ModeType.DRYRUN

    async def execute(self, context: ModeContext) -> ModeResult:
        """Generate action plan without executing."""
        logger.info("Running in DRY-RUN mode - planning only")

        # Get screen context
        elements, active_window = self._get_screen_context(
            self.screen_config.target_app
        )

        # Build prompt
        system_prompt = self._build_system_prompt() + "\n\nMODE: DRY-RUN - Only generate the plan, do NOT execute actions."
        elements_prompt = self._format_elements_for_prompt(elements)

        user_prompt = f"""{elements_prompt}

Active window: {active_window.name if active_window else 'Desktop'}

User request: {context.user_request}

Generate a step-by-step plan to accomplish this request. Output the plan as a series of tool calls."""

        messages = [
            Message(MessageRole.SYSTEM, system_prompt),
            Message(MessageRole.USER, user_prompt),
        ]

        # Add conversation history
        for msg in context.conversation_history:
            messages.append(msg)

        # Get plan from LLM
        try:
            result = await self.llm.complete(
                messages=messages,
                tools=SCREEN_TOOLS,
                tool_choice="auto",
                temperature=0.3,  # Lower temperature for planning
            )
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            return ModeResult(
                success=False,
                actions_executed=[],
                error=f"LLM error: {e}",
            )

        # Parse actions
        actions = self._parse_llm_response(result)

        # Format plan for display
        plan_lines = ["DRY-RUN PLAN:"]
        for i, action in enumerate(actions, 1):
            plan_lines.append(f"  {i}. {action.type.value.upper()}: {action.target}")
            if action.params:
                for k, v in action.params.items():
                    plan_lines.append(f"      {k}: {v}")

        plan_text = "\n".join(plan_lines)
        logger.info(plan_text)

        return ModeResult(
            success=True,
            actions_executed=[],  # No actions executed in dry-run
            final_response=plan_text,
        )