"""Strands tools and cwd-independent local fixture loaders."""

from __future__ import annotations

from decimal import Decimal
import json
import logging
from pathlib import Path
import time
from typing import Any

from strands import tool

from freight_quote.pricing import evaluate_quote_rules
from freight_quote.schemas import (
    FleetAvailability,
    QuoteRequest,
    RouteCosts,
    ToolCallRecord,
)

logger = logging.getLogger("freight_quote.tools")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _norm(value: str) -> str:
    return value.strip().casefold()


def _load_json(filename: str, data_dir: Path | None = None) -> Any:
    path = (data_dir or DATA_DIR) / filename
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_default_request(path: Path | None = None) -> QuoteRequest:
    """Load and validate the default editable quote request fixture."""
    target = path or (DATA_DIR / "quote_request.json")
    with target.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return QuoteRequest.model_validate(payload)


def lookup_fleet_availability(
    origin: str,
    destination: str,
    delivery_window: str,
    *,
    data_dir: Path | None = None,
) -> FleetAvailability:
    """Find a fleet availability record for the exact route and delivery window."""
    rows = _load_json("fleet.json", data_dir=data_dir)
    for row in rows:
        record = FleetAvailability.model_validate(row)
        if (
            _norm(record.origin) == _norm(origin)
            and _norm(record.destination) == _norm(destination)
            and _norm(record.delivery_window) == _norm(delivery_window)
        ):
            return record
    raise ValueError(
        f"No fleet availability record for {origin} -> {destination} ({delivery_window})."
    )


def lookup_route_costs(
    origin: str,
    destination: str,
    *,
    data_dir: Path | None = None,
) -> RouteCosts:
    """Find a route cost record for the exact route."""
    rows = _load_json("route_costs.json", data_dir=data_dir)
    for row in rows:
        record = RouteCosts.model_validate(row)
        if (
            _norm(record.origin) == _norm(origin)
            and _norm(record.destination) == _norm(destination)
        ):
            return record
    raise ValueError(f"No route cost record for {origin} -> {destination}.")


def _log_tool_call(
    audit_log: list[ToolCallRecord],
    tool_name: str,
    arguments: dict[str, Any],
    start: float,
    *,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    outcome = "ok" if error is None else "error"
    record = ToolCallRecord(
        tool_name=tool_name,
        arguments=arguments,
        result=result,
        outcome=outcome,
        elapsed_ms=elapsed_ms,
        error=error,
    )
    audit_log.append(record)
    logger.info("tool=%s outcome=%s elapsed_ms=%.2f", tool_name, outcome, elapsed_ms)


def build_quote_tools(
    audit_log: list[ToolCallRecord],
    *,
    data_dir: Path | None = None,
) -> list[Any]:
    """Build the three Strands tools bound to a request-scoped audit log."""

    @tool
    def check_fleet_availability(
        origin: str,
        destination: str,
        delivery_window: str,
    ) -> dict[str, Any]:
        """Check whether a truck is available for the given route and delivery window."""
        args = {
            "origin": origin,
            "destination": destination,
            "delivery_window": delivery_window,
        }
        start = time.perf_counter()
        try:
            record = lookup_fleet_availability(
                origin, destination, delivery_window, data_dir=data_dir
            )
            payload = record.model_dump(mode="json")
            _log_tool_call(audit_log, "check_fleet_availability", args, start, result=payload)
            return payload
        except Exception as exc:
            _log_tool_call(audit_log, "check_fleet_availability", args, start, error=str(exc))
            return {"error": str(exc)}

    @tool
    def get_route_costs(origin: str, destination: str) -> dict[str, Any]:
        """Fetch server-side round-trip cost and confirmed return-load revenue for a route."""
        args = {"origin": origin, "destination": destination}
        start = time.perf_counter()
        try:
            record = lookup_route_costs(origin, destination, data_dir=data_dir)
            payload = record.model_dump(mode="json")
            _log_tool_call(audit_log, "get_route_costs", args, start, result=payload)
            return payload
        except Exception as exc:
            _log_tool_call(audit_log, "get_route_costs", args, start, error=str(exc))
            return {"error": str(exc)}

    @tool
    def evaluate_quote(
        origin: str,
        destination: str,
        delivery_window: str,
        weekly_frequency: int,
        outbound_price: str,
        return_load_confirmed: bool,
        margin_floor: str = "0.15",
    ) -> dict[str, Any]:
        """Run deterministic feasibility and pricing rules for the structured quote request."""
        args = {
            "origin": origin,
            "destination": destination,
            "delivery_window": delivery_window,
            "weekly_frequency": weekly_frequency,
            "outbound_price": str(outbound_price),
            "return_load_confirmed": bool(return_load_confirmed),
            "margin_floor": str(margin_floor),
        }
        start = time.perf_counter()
        try:
            request = QuoteRequest(
                origin=origin,
                destination=destination,
                weekly_frequency=weekly_frequency,
                delivery_window=delivery_window,
                outbound_price=Decimal(str(outbound_price)),
                return_load_confirmed=bool(return_load_confirmed),
                margin_floor=Decimal(str(margin_floor)),
                currency="USD",
            )
            fleet = lookup_fleet_availability(
                request.origin,
                request.destination,
                request.delivery_window,
                data_dir=data_dir,
            )
            route_costs = lookup_route_costs(
                request.origin,
                request.destination,
                data_dir=data_dir,
            )
            evaluation = evaluate_quote_rules(request, fleet, route_costs)
            payload = evaluation.model_dump(mode="json")
            _log_tool_call(audit_log, "evaluate_quote", args, start, result=payload)
            return payload
        except Exception as exc:
            _log_tool_call(audit_log, "evaluate_quote", args, start, error=str(exc))
            return {"error": str(exc)}

    return [check_fleet_availability, get_route_costs, evaluate_quote]
