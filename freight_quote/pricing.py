"""Deterministic freight pricing and feasibility rules.

Kept strictly independent of Strands, Ollama, and FastAPI.
All monetary calculations use Decimal arithmetic. Comparisons happen
before rounding values for display.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from freight_quote.schemas import (
    FleetAvailability,
    PricingEvaluation,
    QuoteRequest,
    RouteCosts,
)

TWO_DP = Decimal("0.01")
WHOLE_DOLLAR = Decimal("1")
ONE_HUNDRED = Decimal("100")


def _normalize_label(value: str) -> str:
    return value.strip().casefold()


def _verify_alignment(
    request: QuoteRequest,
    fleet: FleetAvailability,
    route_costs: RouteCosts,
) -> None:
    if (
        _normalize_label(fleet.origin) != _normalize_label(request.origin)
        or _normalize_label(fleet.destination) != _normalize_label(request.destination)
    ):
        raise ValueError(
            "Fleet availability route does not match quote request route."
        )
    if _normalize_label(fleet.delivery_window) != _normalize_label(
        request.delivery_window
    ):
        raise ValueError(
            "Fleet availability delivery window does not match quote request."
        )
    if (
        _normalize_label(route_costs.origin) != _normalize_label(request.origin)
        or _normalize_label(route_costs.destination)
        != _normalize_label(request.destination)
    ):
        raise ValueError("Route costs do not match quote request route.")
    if route_costs.currency != request.currency:
        raise ValueError("Route cost currency does not match quote request currency.")


def calculate_minimum_quote(net_route_cost: Decimal, margin_floor: Decimal) -> Decimal:
    """Return minimum whole-dollar outbound quote meeting the margin floor."""
    if net_route_cost <= 0:
        return Decimal("0")
    if margin_floor >= 1 or margin_floor < 0:
        raise ValueError("margin_floor must be in [0, 1).")
    exact_min = net_route_cost / (Decimal("1") - margin_floor)
    return exact_min.to_integral_value(rounding=ROUND_CEILING)


def evaluate_quote_rules(
    request: QuoteRequest,
    fleet: FleetAvailability,
    route_costs: RouteCosts,
) -> PricingEvaluation:
    """Evaluate feasibility, net route cost, margin, minimum price, and decision."""
    _verify_alignment(request, fleet, route_costs)

    outbound_price = request.outbound_price
    round_trip_cost = route_costs.round_trip_cost
    return_load_credit = (
        route_costs.confirmed_return_load_revenue
        if request.return_load_confirmed
        else Decimal("0")
    )
    net_route_cost = round_trip_cost - return_load_credit

    # Exact ratio before display rounding so $1,588 fails and $1,589 passes 15%.
    margin_ratio = (outbound_price - net_route_cost) / outbound_price
    meets_margin_floor = margin_ratio >= request.margin_floor
    minimum_price = calculate_minimum_quote(net_route_cost, request.margin_floor)

    feasible = bool(fleet.available and fleet.available_trucks > 0)

    if not feasible:
        recommendation = "Decline"
    elif not meets_margin_floor:
        recommendation = "Reprice required"
    else:
        recommendation = "Ready for approval"

    return PricingEvaluation(
        origin=request.origin,
        destination=request.destination,
        delivery_window=request.delivery_window,
        weekly_frequency=request.weekly_frequency,
        return_load_confirmed=request.return_load_confirmed,
        outbound_price=outbound_price.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        round_trip_cost=round_trip_cost.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        return_load_credit=return_load_credit.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        net_route_cost=net_route_cost.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        margin_on_outbound_quote=margin_ratio,
        margin_percent_display=(margin_ratio * ONE_HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        ),
        margin_floor=request.margin_floor,
        margin_floor_percent_display=(request.margin_floor * ONE_HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        ),
        minimum_price=minimum_price.quantize(WHOLE_DOLLAR, rounding=ROUND_CEILING),
        meets_margin_floor=meets_margin_floor,
        feasible=feasible,
        recommendation=recommendation,
        currency=request.currency,
    )
