"""Deterministic cost rules. Everything here is plain code covered by unit tests."""

from typing import Optional


def arnona_per_month(amount: Optional[int], period_months: Optional[int]) -> Optional[float]:
    """Convert an arnona amount to a monthly figure.

    Returns None when the amount or its period is unknown: an unknown
    value stays unknown and is never guessed.
    """
    if amount is None or period_months is None:
        return None
    if period_months < 1:
        raise ValueError(f"period_months must be at least 1, got {period_months}")
    return amount / period_months