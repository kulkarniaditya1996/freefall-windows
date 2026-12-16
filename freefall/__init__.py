"""
Windows Freefall - Voice + Screen AI Agent for Windows

A Windows-native voice-controlled screen automation agent inspired by Freefall (macOS).
Hold Ctrl+Space, speak a request, and it executes actions through Windows UI Automation.
"""

__version__ = "0.1.0"
__author__ = "Windows Freefall Contributors"
__license__ = "MIT"

from freefall.config import Config, load_config
from freefall.cli import main

__all__ = [
    "Config",
    "load_config",
    "main",
    "__version__",
]