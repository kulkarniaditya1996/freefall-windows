"""
Guide mode - explains and highlights, never acts.
"""

from typing import List, Optional
from freefall.modes.base import BaseMode, ModeContext, ModeResult, ModeType
from freefall.llm.base import Message, MessageRole
from freefall.screen.uia import UIElement, get_uia
from freefall.config import ModeConfig, ScreenConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class GuideMode(BaseMode):
    """Guide mode: explains what to do, highlights elements, never executes."""

    @property
    def mode_type(self) -> ModeType:
        return ModeType.GUIDE

    async def execute(self, context: ModeContext) -> ModeResult:
        """Generate guidance without executing."""
        logger.info("Running in GUIDE mode - explanation only")

        # Get screen context
        elements, active_window = self._get_screen_context(
            self.screen_config.target_app
        )

        # Build prompt for guidance
        system_prompt = """You are a helpful Windows guide. You can see the screen and explain how to accomplish tasks.

DO NOT use tool calls. Instead, provide a clear, step-by-step explanation of what the user should do.
Highlight specific elements by name and location. Be concise and practical."""

        elements_prompt = self._format_elements_for_prompt(elements)

        user_prompt = f"""{elements_prompt}

Active window: {active_window.name if active_window else 'Desktop'}

User request: {context.user_request}

Explain how to accomplish this task step by step. Reference specific UI elements by name."""

        messages = [
            Message(MessageRole.SYSTEM, system_prompt),
            Message(MessageRole.USER, user_prompt),
        ]

        for msg in context.conversation_history:
            messages.append(msg)

        try:
            result = await self.llm.complete(
                messages=messages,
                tools=[],  # No tools in guide mode
                temperature=0.7,
            )
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            return ModeResult(
                success=False,
                actions_executed=[],
                error=f"LLM error: {e}",
            )

        # Format guidance with highlights
        guidance = result.content

        # Add visual hints (element references)
        hint_lines = ["\n💡 Referenced elements:"]
        for elem in elements[:10]:  # Top 10 elements
            hint_lines.append(f"  • [{elem.control_type}] '{elem.name}' at {elem.center}")

        full_response = guidance + "\n" + "\n".join(hint_lines)

        return ModeResult(
            success=True,
            actions_executed=[],
            final_response=full_response,
        )