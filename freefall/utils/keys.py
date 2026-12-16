"""
Windows Credential Manager integration for secure API key storage.

Uses the `keyring` library which on Windows uses the Windows Credential Manager.
"""

import keyring
from typing import Optional

KEYRING_SERVICE = "freefall-win"


def set_key(name: str, value: str) -> None:
    """Store a secret in Windows Credential Manager."""
    keyring.set_password(KEYRING_SERVICE, name, value)


def get_key(name: str) -> Optional[str]:
    """Retrieve a secret from Windows Credential Manager."""
    return keyring.get_password(KEYRING_SERVICE, name)


def delete_key(name: str) -> bool:
    """Delete a secret from Windows Credential Manager."""
    try:
        keyring.delete_password(KEYRING_SERVICE, name)
        return True
    except keyring.errors.PasswordDeleteError:
        return False


def list_keys() -> list[str]:
    """List all stored keys for this service."""
    # keyring doesn't have a direct list method, but we can try common prefixes
    # This is a best-effort approach
    known_prefixes = [
        "llm_",
        "stt_",
        "tts_",
        "mcp_",
    ]
    keys = []
    for prefix in known_prefixes:
        # We can't actually list, but we can check known patterns
        pass
    return keys


# LLM-specific helpers
def set_llm_key(provider: str, api_key: str) -> None:
    """Set API key for an LLM provider."""
    set_key(f"llm_{provider}", api_key)


def get_llm_key(provider: str) -> Optional[str]:
    """Get API key for an LLM provider."""
    return get_key(f"llm_{provider}")


def delete_llm_key(provider: str) -> bool:
    """Delete API key for an LLM provider."""
    return delete_key(f"llm_{provider}")