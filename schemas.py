"""Data structures shared across the project."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class CostItem(BaseModel):
    """One cost that may come on top of the rent. Unknown stays unknown, never guessed."""

    status: Literal["included", "extra", "none", "unknown"] = Field(
        description=(
            "included = already inside the rent. "
            "extra = paid on top of the rent. "
            "none = the listing says explicitly that this cost does not exist. "
            "unknown = not mentioned, or not clear."
        )
    )
    amount: Optional[int] = Field(None, description="Amount in ILS exactly as written. Null if no number is written.")
    period_months: Optional[int] = Field(
        None, ge=1, le=12,
        description="Number of months the amount covers, only if the listing states it: 1 = monthly, 2 = bi-monthly. Null if not stated.",
    )
    wording: Optional[str] = Field(
        None,
        description="The listing's own Hebrew words about the size of this cost when no number is written, for example 'סמלי'. Null otherwise.",
    )


class Costs(BaseModel):
    """Costs found in the listing text."""

    rent_monthly: Optional[int] = Field(None, description="Rent in ILS per month")
    vaad: CostItem = Field(description="Building maintenance fee (vaad bayit)")
    arnona: CostItem = Field(description="Municipal tax (arnona)")
    broker_fee: CostItem = Field(description="Broker fee (dmei tivuch) paid by the renter")
    evidence: str = Field(description="Short Hebrew quote the answer relies on")