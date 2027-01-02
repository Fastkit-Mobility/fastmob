"""Shared time conversion for models and trajectory matching."""

from datetime import timezone


def unix_seconds(value) -> float:
    """Interpret naive dates as UTC, preserving explicit offsets."""
    if value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()
