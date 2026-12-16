"""
Modes package for Windows Freefall.
"""

from freefall.modes.base import BaseMode, ModeContext, ModeResult, ModeType
from freefall.modes.dryrun import DryRunMode
from freefall.modes.drive import DriveMode
from freefall.modes.background import BackgroundMode
from freefall.modes.guide import GuideMode

# Mode registry
MODE_CLASSES = {
    ModeType.DRYRUN: DryRunMode,
    ModeType.DRIVE: DriveMode,
    ModeType.BACKGROUND: BackgroundMode,
    ModeType.GUIDE: GuideMode,
}


def create_mode(mode_type: ModeType, mode_config: "ModeConfig", screen_config: "ScreenConfig", llm_provider):
    """Create a mode instance by type."""
    mode_class = MODE_CLASSES.get(mode_type)
    if not mode_class:
        raise ValueError(f"Unknown mode: {mode_type}")
    return mode_class(mode_config, screen_config, llm_provider)


def get_available_modes() -> list[ModeType]:
    """Get list of available mode types."""
    return list(MODE_CLASSES.keys())


__all__ = [
    "BaseMode",
    "ModeContext",
    "ModeResult",
    "ModeType",
    "DryRunMode",
    "DriveMode",
    "BackgroundMode",
    "GuideMode",
    "create_mode",
    "get_available_modes",
    "MODE_CLASSES",
]