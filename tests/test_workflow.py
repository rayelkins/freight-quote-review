"""Workflow validation and failure tests using stubs. No Ollama required."""

from __future__ import annotations

from decimal import Decimal
import unittest

from pydantic import ValidationError

from freight_quote.schemas import QuoteRequest, ToolCallRecord
from freight_quote.workflow import evaluate_quote_workflow


def _valid_request(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "origin": "Chicago, IL",
        "destination": "Atlanta, GA",
        "weekly_frequency": 1,
        "delivery_window": "Mon 06:00-10:00",
        "outbound_price": "1500",
        "return_load_confirmed": True,
        "margin_floor": "0.15",
        "currency": "USD",
    }
    payload.update(overrides)
    return payload


def _call_tool_by_name(tools: list[object], name: str, **kwargs: object) -> object:
    for tool_fn in tools:
        tool_name = getattr(tool_fn, "tool_name", None) or getattr(tool_fn, "__name__", None)
        if tool_name == name:
            return tool_fn(**kwargs)
    raise AssertionError(f"Tool not found: {name}")


class WorkflowValidationTests(unittest.TestCase):
    def test_invalid_request_rejected_before_calling_model(self) -> None:
        called = False

        def stub_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            nonlocal called
            called = True
            return "should not run"

        with self.assertRaises(ValidationError):
            evaluate_quote_workflow(
                _valid_request(delivery_window=""),
                agent_runner=stub_runner,
            )
        self.assertFalse(called)

    def test_missing_price_rejected_before_calling_model(self) -> None:
        called = False

        def stub_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            nonlocal called
            called = True
            return "should not run"

        bad = _valid_request()
        bad.pop("outbound_price")
        with self.assertRaises(ValidationError):
            evaluate_quote_workflow(bad, agent_runner=stub_runner)
        self.assertFalse(called)

    def test_happy_path_with_confirmed_return_load(self) -> None:
        def stub_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            _call_tool_by_name(
                tools,
                "check_fleet_availability",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
            )
            _call_tool_by_name(
                tools,
                "get_route_costs",
                origin=request.origin,
                destination=request.destination,
            )
            _call_tool_by_name(
                tools,
                "evaluate_quote",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
                weekly_frequency=request.weekly_frequency,
                outbound_price=str(request.outbound_price),
                return_load_confirmed=request.return_load_confirmed,
                margin_floor=str(request.margin_floor),
            )
            return "Prose claiming Decline (must never override Python decision)."

        result = evaluate_quote_workflow(_valid_request(), agent_runner=stub_runner)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.recommendation, "Ready for approval")
        self.assertTrue(result.approval_allowed)
        self.assertEqual(result.net_cost, Decimal("1200.00"))
        self.assertEqual(result.margin_percent_display, Decimal("20.00"))
        self.assertIn("Decline", result.agent_explanation or "")

    def test_missing_tool_call_returns_needs_review(self) -> None:
        def stub_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            _call_tool_by_name(
                tools,
                "evaluate_quote",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
                weekly_frequency=request.weekly_frequency,
                outbound_price=str(request.outbound_price),
                return_load_confirmed=request.return_load_confirmed,
                margin_floor=str(request.margin_floor),
            )
            return "Skipped fleet and cost tools."

        result = evaluate_quote_workflow(_valid_request(), agent_runner=stub_runner)
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.recommendation, "Needs review")
        self.assertFalse(result.approval_allowed)
        self.assertTrue(result.supporting_evidence.validation_issues)

    def test_mismatched_return_load_scenario_returns_needs_review(self) -> None:
        def stub_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            _call_tool_by_name(
                tools,
                "check_fleet_availability",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
            )
            _call_tool_by_name(
                tools,
                "get_route_costs",
                origin=request.origin,
                destination=request.destination,
            )
            # Wrong scenario: passes True when request asked for False
            _call_tool_by_name(
                tools,
                "evaluate_quote",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
                weekly_frequency=request.weekly_frequency,
                outbound_price=str(request.outbound_price),
                return_load_confirmed=True,
                margin_floor=str(request.margin_floor),
            )
            return "Ready for approval!"

        result = evaluate_quote_workflow(
            _valid_request(return_load_confirmed=False),
            agent_runner=stub_runner,
        )
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.recommendation, "Needs review")
        self.assertFalse(result.approval_allowed)
        self.assertTrue(
            any("evaluate_quote arguments" in issue for issue in result.supporting_evidence.validation_issues)
        )

    def test_ollama_failure_returns_needs_review_error(self) -> None:
        def failing_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            raise ConnectionError("Failed to connect to Ollama at http://127.0.0.1:11434")

        result = evaluate_quote_workflow(_valid_request(), agent_runner=failing_runner)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.recommendation, "Needs review")
        self.assertFalse(result.approval_allowed)
        self.assertIsNone(result.price)
        self.assertIsNone(result.agent_explanation)
        self.assertIn("Ollama", result.error or "")

    def test_tampered_tool_result_returns_needs_review(self) -> None:
        def tampered_runner(request: QuoteRequest, tools: list[object], log: list[ToolCallRecord]) -> str:
            _call_tool_by_name(
                tools,
                "check_fleet_availability",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
            )
            _call_tool_by_name(
                tools,
                "get_route_costs",
                origin=request.origin,
                destination=request.destination,
            )
            _call_tool_by_name(
                tools,
                "evaluate_quote",
                origin=request.origin,
                destination=request.destination,
                delivery_window=request.delivery_window,
                weekly_frequency=request.weekly_frequency,
                outbound_price=str(request.outbound_price),
                return_load_confirmed=request.return_load_confirmed,
                margin_floor=str(request.margin_floor),
            )
            # Tamper with the logged pricing result
            assert log[-1].result is not None
            log[-1].result["net_route_cost"] = "1.00"
            return "Tampered."

        result = evaluate_quote_workflow(_valid_request(), agent_runner=tampered_runner)
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.recommendation, "Needs review")
        self.assertFalse(result.approval_allowed)


if __name__ == "__main__":
    unittest.main()
