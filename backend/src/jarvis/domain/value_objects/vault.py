from enum import Enum


class VaultScope(str, Enum):
    PERSONAL = "personal"
    CAREER = "career"
    COMPANY = "company"


class VaultBoundaryViolationError(Exception):
    """Raised when an operation attempts to cross isolated vault boundaries."""
