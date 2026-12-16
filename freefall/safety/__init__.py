"""
Safety package for Windows Freefall.
"""

from freefall.safety.gate import SafetyGate, SafetyAssessment, RiskLevel, get_safety_gate

__all__ = [
    "SafetyGate",
    "SafetyAssessment",
    "RiskLevel",
    "get_safety_gate",
]