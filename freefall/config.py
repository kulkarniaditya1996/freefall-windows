"""
Configuration management for Windows Freefall.

Supports YAML config file + Windows Credential Manager for API keys.
"""

import os
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, field, asdict

import yaml
import keyring
from pydantic import BaseModel, Field


CONFIG_DIR = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "freefall"
CONFIG_FILE = CONFIG_DIR / "config.yaml"
KEYRING_SERVICE = "freefall-win"


class LLMProviderConfig(BaseModel):
    """Configuration for a single LLM provider."""
    enabled: bool = True
    api_key: Optional[str] = None  # Stored in keyring
    model: str = ""
    base_url: Optional[str] = None
    extra_params: dict[str, Any] = Field(default_factory=dict)


class STTConfig(BaseModel):
    """Speech-to-text configuration."""
    provider: str = "whisper-local"  # whisper-local, whisper-api, windows
    model: str = "base"  # tiny, base, small, medium, large-v3
    device: str = "auto"  # auto, cpu, cuda
    language: Optional[str] = None  # None = auto-detect
    beam_size: int = 5
    vad_filter: bool = True


class TTSConfig(BaseModel):
    """Text-to-speech configuration."""
    provider: str = "pyttsx3"  # pyttsx3, windows-sapi
    voice_id: Optional[str] = None
    rate: int = 200
    volume: float = 1.0


class HotkeyConfig(BaseModel):
    """Global hotkey configuration."""
    key: str = "ctrl+space"  # pynput format
    hold_duration: float = 0.3  # Minimum hold time to activate


class ScreenConfig(BaseModel):
    """Screen control configuration."""
    backend: str = "uiautomation"  # uiautomation, pywinauto
    capture_method: str = "mss"  # mss, pil, uia
    target_app: Optional[str] = None  # Window title/class to target (Background mode)
    screenshot_quality: int = 80


class SafetyConfig(BaseModel):
    """Safety gate configuration."""
    enabled: bool = True
    risky_actions: list[str] = Field(default_factory=lambda: [
        "delete", "send", "submit", "confirm", "admin", "sudo",
        "format", "remove", "uninstall", "purchase", "pay"
    ])
    require_confirmation: bool = True
    auto_confirm_trusted: bool = False


class MCPConfig(BaseModel):
    """MCP server configuration."""
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8765
    transport: str = "stdio"  # stdio, sse


class MemoryConfig(BaseModel):
    """Memory/persistence configuration."""
    enabled: bool = True
    max_entries: int = 1000
    db_path: Optional[str] = None  # Default: config_dir/memory.db


class DryRunModeConfig(BaseModel):
    """Dry-run mode configuration."""
    show_plan: bool = True
    max_steps: int = 20


class BackgroundModeConfig(BaseModel):
    """Background mode configuration."""
    inject_method: str = "uia"  # uia, messages


class DriveModeConfig(BaseModel):
    """Drive mode configuration."""
    use_pyautogui_fallback: bool = True
    move_duration: float = 0.1
    max_steps: int = 20


class GuideModeConfig(BaseModel):
    """Guide mode configuration."""
    highlight_duration: float = 2.0
    show_coordinates: bool = True


class ModeConfig(BaseModel):
    """Mode-specific configuration."""
    default: str = "drive"  # dryrun, background, drive, guide
    dryrun: DryRunModeConfig = Field(default_factory=DryRunModeConfig)
    background: BackgroundModeConfig = Field(default_factory=BackgroundModeConfig)
    drive: DriveModeConfig = Field(default_factory=DriveModeConfig)
    guide: GuideModeConfig = Field(default_factory=GuideModeConfig)


class Config(BaseModel):
    """Main configuration model."""
    llm: dict[str, LLMProviderConfig] = Field(default_factory=lambda: {
        "anthropic": LLMProviderConfig(model="claude-sonnet-4-5"),
        "openai": LLMProviderConfig(model="gpt-4o"),
        "google": LLMProviderConfig(model="gemini-1.5-pro"),
        "ollama": LLMProviderConfig(model="llama3.1", base_url="http://localhost:11434"),
        "openrouter": LLMProviderConfig(model="anthropic/claude-sonnet-4.5", base_url="https://openrouter.ai/api/v1"),
    })
    stt: STTConfig = Field(default_factory=STTConfig)
    tts: TTSConfig = Field(default_factory=TTSConfig)
    hotkey: HotkeyConfig = Field(default_factory=HotkeyConfig)
    screen: ScreenConfig = Field(default_factory=ScreenConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    mcp: MCPConfig = Field(default_factory=MCPConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    mode: ModeConfig = Field(default_factory=ModeConfig)
    log_level: str = "INFO"
    active_llm: str = "anthropic"  # Default provider


def get_config_path() -> Path:
    """Get the config file path, creating directory if needed."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return CONFIG_FILE


def load_config(path: Optional[Path] = None) -> Config:
    """Load configuration from YAML file."""
    config_path = path or get_config_path()

    if not config_path.exists():
        # Create default config
        config = Config()
        save_config(config, config_path)
        return config

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    # Load API keys from keyring
    if "llm" in data:
        for provider_name, provider_config in data["llm"].items():
            if provider_config.get("api_key") is None:
                key = keyring.get_password(KEYRING_SERVICE, f"llm_{provider_name}")
                if key:
                    provider_config["api_key"] = key

    return Config(**data)


def save_config(config: Config, path: Optional[Path] = None) -> None:
    """Save configuration to YAML file (excluding API keys)."""
    config_path = path or get_config_path()

    # Convert to dict, excluding API keys (stored in keyring)
    data = config.model_dump()

    # Remove API keys from saved config
    if "llm" in data:
        for provider_config in data["llm"].values():
            provider_config.pop("api_key", None)

    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)

    # Save API keys to keyring
    for provider_name, provider_config in config.llm.items():
        if provider_config.api_key:
            keyring.set_password(KEYRING_SERVICE, f"llm_{provider_name}", provider_config.api_key)


def set_api_key(provider: str, api_key: str) -> None:
    """Set API key for a provider (stored in keyring)."""
    keyring.set_password(KEYRING_SERVICE, f"llm_{provider}", api_key)


def get_api_key(provider: str) -> Optional[str]:
    """Get API key for a provider from keyring."""
    return keyring.get_password(KEYRING_SERVICE, f"llm_{provider}")


def delete_api_key(provider: str) -> None:
    """Delete API key for a provider from keyring."""
    try:
        keyring.delete_password(KEYRING_SERVICE, f"llm_{provider}")
    except keyring.errors.PasswordDeleteError:
        pass  # Key didn't exist


def get_active_llm_config(config: Config) -> LLMProviderConfig:
    """Get the configuration for the active LLM provider."""
    return config.llm.get(config.active_llm, config.llm["anthropic"])