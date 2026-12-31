"""Strands agent orchestration and strict tool-evidence verification."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
import logging
import time
from typing import Any, Callable

from pydantic import ValidationError
from strands import Agent
from strands.models.ollama import OllamaModel

from freight_quote.pricing import evaluate_quote_rules
from freight_quote.schemas import (
    FleetAvailability,
    PricingEvaluation,
    QuoteEvaluationResult,
    QuoteRequest,
    QuoteTerms,
    RouteCosts,
    SupportingEvidence,
    ToolCallRecord,
)
from freight_quote.tools import build_quote_tools

logger = logging.getLogger("freight_quote.workflow")

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL_ID = "qwen2.5:3b"
DEFAULT_TIMEOUT_SECONDS = 60.0

SYSTEM_PROMPT = """You are a freight pricing assistant helping a pricing manager review one structured quote request.
Call each required tool exactly once. After all required results are available, give a brief explanation. Do not repeat a successful call.

Required tools (use the exact field values provided in the user message):
1. check_fleet_availability(origin, destination, delivery_window)
2. get_route_costs(origin, destination)
3. evaluate_quote(origin, destination, delivery_window, weekly_frequency, outbound_price, return_load_confirmed, margin_floor)

Rules:
- Copy every argument exactly from the structured request. Do not change, omit, or guess values.
- Python owns feasibility, net cost, margin, minimum price, and the recommendation. Never override tool outputs.
- Write a concise 2-3 sentence explanation citing the exact numbers and recommendation from the tool results."""

AgentRunner = Callable[[QuoteRequest, list[Any], list[ToolCallRecord]], str]


def _norm(value: Any) -> str:
    return str(value).strip().casefold() if value is not None else ""


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _build_terms(request: QuoteRequest) -> QuoteTerms:
    assumption = (
        "Confirmed return load deducted from round-trip cost"
        if request.return_load_confirmed
        else "No confirmed return load; full round-trip cost applied"
    )
    return QuoteTerms(
        origin=request.origin,
        destination=request.destination,
        weekly_frequency=request.weekly_frequency,
        delivery_window=request.delivery_window,
        return_load_confirmed=request.return_load_confirmed,
        return_load_assumption=assumption,
    )


def _match_route(args_or_result: dict[str, Any], request: QuoteRequest) -> bool:
    return _norm(args_or_result.get("origin")) == _norm(request.origin) and _norm(
        args_or_result.get("destination")
    ) == _norm(request.destination)


def verify_tool_evidence(
    request: QuoteRequest,
    audit_log: list[ToolCallRecord],
) -> tuple[SupportingEvidence, list[str]]:
    """Verify every required tool ran with matching arguments and valid results."""
    issues: list[str] = []
    fleet: FleetAvailability | None = None
    route_costs: RouteCosts | None = None
    pricing: PricingEvaluation | None = None

    def latest_ok(name: str) -> ToolCallRecord | None:
        matches = [r for r in audit_log if r.tool_name == name]
        if not matches:
            return None
        return matches[-1]

    # 1. check_fleet_availability
    fleet_call = latest_ok("check_fleet_availability")
    if fleet_call is None:
        issues.append("Missing required tool call: check_fleet_availability.")
    elif fleet_call.outcome != "ok" or not isinstance(fleet_call.result, dict):
        issues.append(
            f"Tool check_fleet_availability failed: {(fleet_call.error or 'invalid result').rstrip('.')}."
        )
    else:
        if not _match_route(fleet_call.arguments, request) or _norm(
            fleet_call.arguments.get("delivery_window")
        ) != _norm(request.delivery_window):
            issues.append(
                "check_fleet_availability arguments do not match requested route/delivery window."
            )
        else:
            try:
                parsed = FleetAvailability.model_validate(fleet_call.result)
                if not _match_route(parsed.model_dump(), request) or _norm(
                    parsed.delivery_window
                ) != _norm(request.delivery_window):
                    issues.append(
                        "check_fleet_availability result does not match requested route/delivery window."
                    )
                else:
                    fleet = parsed
            except ValidationError as exc:
                issues.append(f"check_fleet_availability result invalid: {exc.errors()[0]['msg']}.")

    # 2. get_route_costs
    costs_call = latest_ok("get_route_costs")
    if costs_call is None:
        issues.append("Missing required tool call: get_route_costs.")
    elif costs_call.outcome != "ok" or not isinstance(costs_call.result, dict):
        issues.append(
            f"Tool get_route_costs failed: {(costs_call.error or 'invalid result').rstrip('.')}."
        )
    else:
        if not _match_route(costs_call.arguments, request):
            issues.append("get_route_costs arguments do not match requested route.")
        else:
            try:
                parsed_costs = RouteCosts.model_validate(costs_call.result)
                if (
                    not _match_route(parsed_costs.model_dump(), request)
                    or parsed_costs.currency != request.currency
                ):
                    issues.append(
                        "get_route_costs result does not match requested route/currency."
                    )
                else:
                    route_costs = parsed_costs
            except ValidationError as exc:
                issues.append(f"get_route_costs result invalid: {exc.errors()[0]['msg']}.")

    # 3. evaluate_quote
    eval_call = latest_ok("evaluate_quote")
    if eval_call is None:
        issues.append("Missing required tool call: evaluate_quote.")
    elif eval_call.outcome != "ok" or not isinstance(eval_call.result, dict):
        issues.append(
            f"Tool evaluate_quote failed: {(eval_call.error or 'invalid result').rstrip('.')}."
        )
    else:
        args = eval_call.arguments
        arg_price = _parse_decimal(args.get("outbound_price"))
        arg_floor = _parse_decimal(args.get("margin_floor"))
        arg_freq = args.get("weekly_frequency")
        arg_return = args.get("return_load_confirmed")
        if (
            not _match_route(args, request)
            or _norm(args.get("delivery_window")) != _norm(request.delivery_window)
            or arg_freq != request.weekly_frequency
            or arg_price is None
            or arg_price != request.outbound_price
            or not isinstance(arg_return, bool)
            or arg_return != request.return_load_confirmed
            or arg_floor is None
            or arg_floor != request.margin_floor
        ):
            issues.append(
                "evaluate_quote arguments do not match validated quote request."
            )
        else:
            try:
                parsed_eval = PricingEvaluation.model_validate(eval_call.result)
                if (
                    not _match_route(parsed_eval.model_dump(), request)
                    or _norm(parsed_eval.delivery_window)
                    != _norm(request.delivery_window)
                    or parsed_eval.weekly_frequency != request.weekly_frequency
                    or parsed_eval.return_load_confirmed
                    != request.return_load_confirmed
                    or parsed_eval.outbound_price
                    != request.outbound_price.quantize(Decimal("0.01"))
                    or parsed_eval.margin_floor != request.margin_floor
                    or parsed_eval.currency != request.currency
                ):
                    issues.append(
                        "evaluate_quote result does not match validated quote request."
                    )
                else:
                    pricing = parsed_eval
            except ValidationError as exc:
                issues.append(f"evaluate_quote result invalid: {exc.errors()[0]['msg']}.")

    # Cross-check tool evaluation against deterministic pricing.py output
    if fleet is not None and route_costs is not None and pricing is not None:
        expected = evaluate_quote_rules(request, fleet, route_costs)
        if pricing.model_dump(mode="json") != expected.model_dump(mode="json"):
            issues.append(
                "evaluate_quote output disagrees with deterministic pricing rules."
            )
            pricing = None

    evidence = SupportingEvidence(
        fleet=fleet,
        route_costs=route_costs,
        pricing=pricing,
        tool_calls=list(audit_log),
        validation_issues=issues,
    )
    return evidence, issues


def _default_agent_runner(
    request: QuoteRequest,
    tools: list[Any],
    *,
    model_id: str,
    host: str,
    timeout_seconds: float,
) -> str:
    model_kwargs: dict[str, Any] = {
        "host": host,
        "ollama_client_args": {"timeout": timeout_seconds},
        "model_id": model_id,
        "temperature": 0,
    }
    if model_id.startswith("qwen3"):
        model_kwargs["additional_args"] = {"think": False}
    model = OllamaModel(**model_kwargs)
    agent = Agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        callback_handler=None,
    )
    prompt = (
        "Evaluate this structured freight quote request using all three tools "
        "with the exact values below:\n"
        f"{json.dumps(request.model_dump(mode='json'), indent=2)}"
    )
    response = agent(prompt)
    return str(response).strip()


def evaluate_quote_workflow(
    raw_request: QuoteRequest | dict[str, Any],
    *,
    agent_runner: AgentRunner | None = None,
    model_id: str = DEFAULT_MODEL_ID,
    host: str = DEFAULT_OLLAMA_HOST,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> QuoteEvaluationResult:
    """Validate request, run one Strands agent, verify evidence, and return result."""
    start = time.perf_counter()

    # Validate before creating tools or invoking the model.
    request = (
        raw_request
        if isinstance(raw_request, QuoteRequest)
        else QuoteRequest.model_validate(raw_request)
    )
    terms = _build_terms(request)
    audit_log: list[ToolCallRecord] = []
    tools = build_quote_tools(audit_log)

    try:
        if agent_runner is not None:
            explanation = agent_runner(request, tools, audit_log)
        else:
            explanation = _default_agent_runner(
                request,
                tools,
                model_id=model_id,
                host=host,
                timeout_seconds=timeout_seconds,
            )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        error_msg = f"Ollama/agent evaluation failed: {detail}"
        logger.error("workflow=error elapsed_ms=%.2f error=%s", elapsed_ms, error_msg)
        return QuoteEvaluationResult(
            status="error",
            recommendation="Needs review",
            approval_allowed=False,
            terms=terms,
            supporting_evidence=SupportingEvidence(
                tool_calls=list(audit_log),
                validation_issues=[error_msg],
            ),
            currency=request.currency,
            agent_explanation=None,
            error=error_msg,
            elapsed_ms=elapsed_ms,
        )

    evidence, issues = verify_tool_evidence(request, audit_log)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    if issues or evidence.pricing is None:
        logger.warning(
            "workflow=needs_review elapsed_ms=%.2f issues=%s", elapsed_ms, issues
        )
        return QuoteEvaluationResult(
            status="needs_review",
            recommendation="Needs review",
            approval_allowed=False,
            terms=terms,
            supporting_evidence=evidence,
            currency=request.currency,
            agent_explanation=explanation or None,
            elapsed_ms=elapsed_ms,
        )

    pricing = evidence.pricing
    logger.info(
        "workflow=ok recommendation=%s elapsed_ms=%.2f",
        pricing.recommendation,
        elapsed_ms,
    )
    return QuoteEvaluationResult(
        status="ok",
        recommendation=pricing.recommendation,
        approval_allowed=(pricing.recommendation == "Ready for approval"),
        price=pricing.outbound_price,
        net_cost=pricing.net_route_cost,
        margin=pricing.margin_on_outbound_quote,
        margin_percent_display=pricing.margin_percent_display,
        margin_floor=pricing.margin_floor,
        minimum_price=pricing.minimum_price,
        feasibility=pricing.feasible,
        terms=terms,
        supporting_evidence=evidence,
        currency=pricing.currency,
        agent_explanation=explanation or None,
        elapsed_ms=elapsed_ms,
    )
