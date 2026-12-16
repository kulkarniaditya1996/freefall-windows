"""
Utilities package for Windows Freefall.
"""

from freefall.utils.logger import (
    setup_logging,
    get_logger,
    debug,
    info,
    warning,
    error,
    exception,
)
from freefall.utils.keys import (
    set_key,
    get_key,
    delete_key,
    set_llm_key,
    get_llm_key,
    delete_llm_key,
)

__all__ = [
    "setup_logging",
    "get_logger",
    "debug",
    "info",
    "warning",
    "error",
    "exception",
    "set_key",
    "get_key",
    "delete_key",
    "set_llm_key",
    "get_llm_key",
    "delete_llm_key",
]