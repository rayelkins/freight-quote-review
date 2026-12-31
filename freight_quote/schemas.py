"""Shared Pydantic contracts for the freight quoting workflow."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Recommendation = Literal[
    "Ready for approval",
    "Reprice required",
    "Decline",
    "Needs review",
]

EvaluationStatus = Literal["ok", "needs_review", "error"]


class QuoteRequest(BaseModel):
    """Structured freight quote request validated before calling the agent."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    origin: str = Field(..., min_length=2)
    destination: str = Field(..., min_length=2)
    weekly_frequency: int = Field(..., ge=1, le=14)
    delivery_window: str = Field(..., min_length=2)
    outbound_price: Decimal = Field(..., gt=0)
    return_load_confirmed: bool
    margin_floor: Decimal = Field(default=Decimal("0.15"), ge=0, lt=1)
    currency: Literal["USD"] = "USD"

    @field_validator("origin", "destination", "delivery_window")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class FleetAvailability(BaseModel):
    """Server-side fleet and delivery-window availability record."""

    model_config = ConfigDict(str_strip_whitespace=True)

    origin: str = Field(..., min_length=2)
    destination: str = Field(..., min_length=2)
    delivery_window: str = Field(..., min_length=2)
    available: bool
    available_trucks: int = Field(..., ge=0)
    notes: str = ""


class RouteCosts(BaseModel):
    """Server-side round-trip cost and return-load revenue record."""

    model_config = ConfigDict(str_strip_whitespace=True)

    origin: str = Field(..., min_length=2)
    destination: str = Field(..., min_length=2)
    round_trip_cost: Decimal = Field(..., gt=0)
    confirmed_return_load_revenue: Decimal = Field(..., ge=0)
    currency: Literal["USD"] = "USD"


class PricingEvaluation(BaseModel):
    """Deterministic output produced solely by pricing.py."""

    origin: str
    destination: str
    delivery_window: str
    weekly_frequency: int
    return_load_confirmed: bool
    outbound_price: Decimal
    round_trip_cost: Decimal
    return_load_credit: Decimal
    net_route_cost: Decimal
    margin_on_outbound_quote: Decimal
    margin_percent_display: Decimal
    margin_floor: Decimal
    margin_floor_percent_display: Decimal
    minimum_price: Decimal
    meets_margin_floor: bool
    feasible: bool
    recommendation: Literal["Ready for approval", "Reprice required", "Decline"]
    currency: Literal["USD"] = "USD"


class ToolCallRecord(BaseModel):
    """Captured audit record for a single tool invocation."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    outcome: Literal["ok", "error"]
    elapsed_ms: float = Field(..., ge=0)
    error: str | None = None


class QuoteTerms(BaseModel):
    """Proposed quote terms surfaced separately from agent prose."""

    origin: str
    destination: str
    weekly_frequency: int
    delivery_window: str
    return_load_confirmed: bool
    return_load_assumption: str


class SupportingEvidence(BaseModel):
    """Validated tool evidence tied to the current request and scenario."""

    fleet: FleetAvailability | None = None
    route_costs: RouteCosts | None = None
    pricing: PricingEvaluation | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    validation_issues: list[str] = Field(default_factory=list)


class QuoteEvaluationResult(BaseModel):
    """Final structured workflow result; prose is kept separate from decisions."""

    status: EvaluationStatus
    recommendation: Recommendation
    approval_allowed: bool
    price: Decimal | None = None
    net_cost: Decimal | None = None
    margin: Decimal | None = None
    margin_percent_display: Decimal | None = None
    margin_floor: Decimal | None = None
    minimum_price: Decimal | None = None
    feasibility: bool | None = None
    terms: QuoteTerms
    supporting_evidence: SupportingEvidence
    currency: Literal["USD"] = "USD"
    agent_explanation: str | None = None
    error: str | None = None
    elapsed_ms: float = Field(..., ge=0)
