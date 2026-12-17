"""NOCTURNE expert validation and privacy primitives.

Private-memory access is a separate fail-closed gate; no personal chronicle data is
shipped in the public repository.
"""
from .private_memory_gate import may_access_private_memory
from .validation import ValidationResult, validate_reply

__all__ = ["ValidationResult", "may_access_private_memory", "validate_reply"]
