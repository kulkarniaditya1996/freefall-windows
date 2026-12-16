"""
Safety gate for Windows Freefall.

Assesses risk of actions and prompts for confirmation on risky operations.
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional, List, Callable, Awaitable
from enum import Enum

from freefall.screen.actions import Action, ActionType
from freefall.config import SafetyConfig
from freefall.utils.logger import get_logger

logger = get_logger(__name__)


class RiskLevel(Enum):
    """Risk levels for actions."""
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class SafetyAssessment:
    """Result of safety assessment."""
    risk_level: RiskLevel
    reasons: List[str]
    requires_confirmation: bool
    suggested_action: str = "allow"  # allow, deny, confirm


class SafetyGate:
    """Safety gate that evaluates actions for risk."""

    def __init__(self, config: SafetyConfig):
        self.config = config
        self._confirmation_callback: Optional[Callable[[str], Awaitable[bool]]] = None
        self._trusted_apps: List[str] = []

    def set_confirmation_callback(self, callback: Callable[[str], Awaitable[bool]]) -> None:
        """Set async callback for user confirmation."""
        self._confirmation_callback = callback

    def add_trusted_app(self, app_name: str) -> None:
        """Add an app to the trusted list (auto-confirm)."""
        if app_name not in self._trusted_apps:
            self._trusted_apps.append(app_name)

    def assess(self, action: Action, context: dict = None) -> SafetyAssessment:
        """Assess the risk of an action."""
        if not self.config.enabled:
            return SafetyAssessment(
                risk_level=RiskLevel.SAFE,
                reasons=[],
                requires_confirmation=False,
                suggested_action="allow",
            )

        reasons = []
        risk_level = RiskLevel.SAFE

        # Check action type
        if action.type in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK):
            risk_level, reasons = self._assess_click(action, risk_level, reasons)
        elif action.type == ActionType.TYPE:
            risk_level, reasons = self._assess_type(action, risk_level, reasons)
        elif action.type in (ActionType.PRESS, ActionType.HOTKEY):
            risk_level, reasons = self._assess_keypress(action, risk_level, reasons)
        elif action.type == ActionType.OPEN_APP:
            risk_level, reasons = self._assess_open_app(action, risk_level, reasons)

        # Check for risky keywords in target
        target_text = (action.target or "").lower()
        params_text = " ".join(str(v) for v in action.params.values()).lower()
        combined = f"{target_text} {params_text}"

        for keyword in self.config.risky_actions:
            if keyword.lower() in combined:
                risk_level = max(risk_level, RiskLevel.HIGH, key=lambda r: r.value)
                reasons.append(f"Risky keyword detected: {keyword}")

        # Determine if confirmation needed
        requires_confirmation = (
            self.config.require_confirmation and
            risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
        )

        # Check trusted apps
        if context and context.get("app") in self._trusted_apps:
            if self.config.auto_confirm_trusted:
                requires_confirmation = False

        suggested_action = "allow"
        if risk_level == RiskLevel.CRITICAL:
            suggested_action = "deny"
        elif requires_confirmation:
            suggested_action = "confirm"

        return SafetyAssessment(
            risk_level=risk_level,
            reasons=reasons,
            requires_confirmation=requires_confirmation,
            suggested_action=suggested_action,
        )

    def _assess_click(self, action: Action, risk_level: RiskLevel, reasons: List[str]) -> tuple:
        """Assess click action risk."""
        target = (action.target or "").lower()

        # High risk targets
        high_risk_patterns = [
            r"delete", r"remove", r"uninstall", r"format",
            r"confirm", r"submit", r"send", r"publish",
            r"admin", r"administrator", r"sudo", r"elevate",
            r"shutdown", r"restart", r"power",
        ]

        for pattern in high_risk_patterns:
            if re.search(pattern, target):
                risk_level = max(risk_level, RiskLevel.HIGH, key=lambda r: r.value)
                reasons.append(f"High-risk click target: {pattern}")

        # Critical risk
        critical_patterns = [
            r"format\s+disk", r"delete\s+partition", r"wipe",
            r"registry\s+edit", r"system\s+config",
        ]

        for pattern in critical_patterns:
            if re.search(pattern, target):
                risk_level = RiskLevel.CRITICAL
                reasons.append(f"Critical-risk click target: {pattern}")

        return risk_level, reasons

    def _assess_type(self, action: Action, risk_level: RiskLevel, reasons: List[str]) -> tuple:
        """Assess type action risk."""
        text = action.params.get("text", "").lower()

        # Sensitive data patterns
        sensitive_patterns = [
            r"password", r"secret", r"token", r"key",
            r"credit\s+card", r"ssn", r"social\s+security",
            r"api\s+key", r"private\s+key",
        ]

        for pattern in sensitive_patterns:
            if re.search(pattern, text):
                risk_level = max(risk_level, RiskLevel.MEDIUM, key=lambda r: r.value)
                reasons.append(f"Potentially sensitive text input: {pattern}")

        # Command injection risk
        if any(c in text for c in [";", "&", "|", "`", "$("]):
            risk_level = max(risk_level, RiskLevel.HIGH, key=lambda r: r.value)
            reasons.append("Possible command injection in typed text")

        return risk_level, reasons

    def _assess_keypress(self, action: Action, risk_level: RiskLevel, reasons: List[str]) -> tuple:
        """Assess keypress/hotkey risk."""
        keys = (action.target or action.params.get("keys", "")).lower()

        # Dangerous key combinations
        dangerous_combos = [
            "ctrl+alt+del", "ctrl+shift+esc",  # Task manager / security
            "win+r", "win+x",  # Run / Power user menu
            "alt+f4",  # Close window
            "ctrl+w", "ctrl+f4",  # Close tab
            "ctrl+shift+t",  # Reopen closed tab (could be surprising)
        ]

        for combo in dangerous_combos:
            if combo in keys:
                risk_level = max(risk_level, RiskLevel.MEDIUM, key=lambda r: r.value)
                reasons.append(f"Potentially disruptive hotkey: {combo}")

        return risk_level, reasons

    def _assess_open_app(self, action: Action, risk_level: RiskLevel, reasons: List[str]) -> tuple:
        """Assess open app risk."""
        app = (action.target or action.params.get("name", "")).lower()
        path = action.params.get("path", "").lower()

        # System tools
        system_apps = [
            "regedit", "regedt32",  # Registry editor
            "cmd", "powershell", "pwsh",  # Shells
            "msconfig", "services.msc", "gpedit.msc",  # System config
            "diskmgmt.msc", "diskpart",  # Disk management
            "taskmgr",  # Task manager
        ]

        for sys_app in system_apps:
            if sys_app in app or sys_app in path:
                risk_level = max(risk_level, RiskLevel.HIGH, key=lambda r: r.value)
                reasons.append(f"System administration tool: {sys_app}")

        return risk_level, reasons

    async def check_and_confirm(self, action: Action, context: dict = None) -> bool:
        """
        Check action safety and request confirmation if needed.

        Returns:
            True if action should proceed, False if denied
        """
        assessment = self.assess(action, context)

        if assessment.suggested_action == "deny":
            logger.warning(f"Action denied by safety gate: {assessment.reasons}")
            return False

        if not assessment.requires_confirmation or not self._confirmation_callback:
            return True

        # Build confirmation message
        msg = self._build_confirmation_message(action, assessment)

        try:
            confirmed = await self._confirmation_callback(msg)
            if confirmed:
                logger.info(f"User confirmed risky action: {action.type.value}")
                return True
            else:
                logger.info(f"User denied risky action: {action.type.value}")
                return False
        except Exception as e:
            logger.error(f"Confirmation callback failed: {e}")
            return False

    def _build_confirmation_message(self, action: Action, assessment: SafetyAssessment) -> str:
        """Build user-friendly confirmation message."""
        risk_emoji = {
            RiskLevel.SAFE: "✅",
            RiskLevel.LOW: "🟢",
            RiskLevel.MEDIUM: "🟡",
            RiskLevel.HIGH: "🟠",
            RiskLevel.CRITICAL: "🔴",
        }

        emoji = risk_emoji.get(assessment.risk_level, "❓")

        lines = [
            f"{emoji} Safety Check - {assessment.risk_level.value.upper()} Risk",
            f"Action: {action.type.value.upper()}",
        ]

        if action.target:
            lines.append(f"Target: {action.target}")

        if action.params:
            for k, v in action.params.items():
                if k not in ("clear_first",):  # Skip internal params
                    lines.append(f"  {k}: {v}")

        if assessment.reasons:
            lines.append("\nReasons:")
            for reason in assessment.reasons:
                lines.append(f"  • {reason}")

        lines.append("\nProceed with this action?")

        return "\n".join(lines)


# Global safety gate instance
_safety_gate: Optional[SafetyGate] = None


def get_safety_gate(config: Optional[SafetyConfig] = None) -> SafetyGate:
    """Get or create safety gate singleton."""
    global _safety_gate
    if _safety_gate is None:
        if config is None:
            from freefall.config import load_config
            config = load_config().safety
        _safety_gate = SafetyGate(config)
    return _safety_gate