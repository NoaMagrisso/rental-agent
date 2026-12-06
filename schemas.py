"""Data structures shared across the project."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

class Costs(BaseModel):
    """Costs found in the listing text. Unknown stays unknown, never guessed."""

    rent_monthly: Optional[int] = Field(None, description="Rent in ILS per month")
    vaad_included: Literal["yes", "no", "unknown"] = Field(
        description="Is building maintenance (vaad bayit) included in the rent?"
    )
    vaad_monthly: Optional[int] = Field(None, description="Vaad bayit amount in ILS per month, if written")
    arnona_amount: Optional[int] = Field(None, description="Arnona as written")
    arnona_period_months: Optional[int] = Field(
        None, ge=1, le=12,
        description="Number of months the arnona amount covers: 1 if monthly, 2 if bi-monthly. Null if not written.",
    )
    broker_fee: Literal["yes", "no", "unknown"]
    evidence: str = Field(description="Short Hebrew quote the answer relies on")
