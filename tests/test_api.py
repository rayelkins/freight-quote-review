"""API contract tests using FastAPI TestClient with a stubbed workflow."""

from __future__ import annotations

from decimal import Decimal
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from freight_quote.api import SANITIZED_SERVICE_ERROR, app
from freight_quote.pricing import evaluate_quote_rules
from freight_quote.schemas import (
    FleetAvailability,
    QuoteEvaluationResult,
    QuoteRequest,
    QuoteTerms,
    RouteCosts,
    SupportingEvidence,
)


def _sample_payload(**overrides: object) -> dict[str, object]:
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


def _stub_ok_result(request: QuoteRequest, *, available: bool = True) -> QuoteEvaluationResult:
    fleet = FleetAvailability(
        origin=request.origin,
        destination=request.destination,
        delivery_window=request.delivery_window,
        available=available,
        available_trucks=2 if available else 0,
    )
    costs = RouteCosts(
        origin=request.origin,
        destination=request.destination,
        round_trip_cost=Decimal("1350"),
        confirmed_return_load_revenue=Decimal("150"),
        currency="USD",
    )
    pricing = evaluate_quote_rules(request, fleet, costs)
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
        terms=QuoteTerms(
            origin=request.origin,
            destination=request.destination,
            weekly_frequency=request.weekly_frequency,
            delivery_window=request.delivery_window,
            return_load_confirmed=request.return_load_confirmed,
            return_load_assumption=(
                "Confirmed return load deducted from round-trip cost"
                if request.return_load_confirmed
                else "No confirmed return load; full round-trip cost applied"
            ),
        ),
        supporting_evidence=SupportingEvidence(fleet=fleet, route_costs=costs, pricing=pricing),
        currency="USD",
        agent_explanation="Stub explanation kept separate from decision fields.",
        elapsed_ms=12.5,
    )


class FreightQuoteApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_get_demo_request_matches_fixture(self) -> None:
        resp = self.client.get("/quotes/demo-request")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["origin"], "Chicago, IL")
        self.assertEqual(body["destination"], "Atlanta, GA")
        self.assertEqual(body["weekly_frequency"], 1)
        self.assertEqual(body["delivery_window"], "Mon 06:00-10:00")
        self.assertEqual(body["outbound_price"], "1500")
        self.assertTrue(body["return_load_confirmed"])
        self.assertEqual(body["currency"], "USD")

    def test_evaluate_ready_for_approval_contract(self) -> None:
        with patch("freight_quote.api.evaluate_quote_workflow") as mock_wf:
            mock_wf.side_effect = lambda req: _stub_ok_result(req)
            resp = self.client.post("/quotes/evaluate", json=_sample_payload())

        self.assertEqual(resp.status_code, 200)
        mock_wf.assert_called_once()
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["recommendation"], "Ready for approval")
        self.assertTrue(body["approval_allowed"])
        self.assertEqual(body["price"], "1500.00")
        self.assertEqual(body["net_cost"], "1200.00")
        self.assertEqual(body["margin"], "0.2")
        self.assertEqual(body["margin_percent_display"], "20.00")
        self.assertEqual(body["margin_floor"], "0.15")
        self.assertEqual(body["minimum_price"], "1412")
        self.assertTrue(body["feasibility"])
        self.assertEqual(body["currency"], "USD")
        self.assertEqual(body["terms"]["weekly_frequency"], 1)
        self.assertEqual(body["terms"]["delivery_window"], "Mon 06:00-10:00")
        self.assertIn("Stub explanation", body["agent_explanation"])

    def test_evaluate_reprice_and_decline_are_valid_200_responses(self) -> None:
        with patch("freight_quote.api.evaluate_quote_workflow") as mock_wf:
            mock_wf.side_effect = lambda req: _stub_ok_result(req, available=True)
            reprice = self.client.post(
                "/quotes/evaluate",
                json=_sample_payload(return_load_confirmed=False),
            )
        self.assertEqual(reprice.status_code, 200)
        self.assertEqual(reprice.json()["recommendation"], "Reprice required")
        self.assertFalse(reprice.json()["approval_allowed"])
        self.assertEqual(reprice.json()["minimum_price"], "1589")

        with patch("freight_quote.api.evaluate_quote_workflow") as mock_wf:
            mock_wf.side_effect = lambda req: _stub_ok_result(req, available=False)
            decline = self.client.post("/quotes/evaluate", json=_sample_payload())
        self.assertEqual(decline.status_code, 200)
        self.assertEqual(decline.json()["recommendation"], "Decline")
        self.assertFalse(decline.json()["approval_allowed"])
        self.assertFalse(decline.json()["feasibility"])

    def test_missing_required_field_rejected_before_workflow(self) -> None:
        bad = _sample_payload()
        bad.pop("delivery_window")
        with patch("freight_quote.api.evaluate_quote_workflow") as mock_wf:
            resp = self.client.post("/quotes/evaluate", json=bad)
        self.assertEqual(resp.status_code, 422)
        mock_wf.assert_not_called()

    def test_client_supplied_cost_or_model_id_rejected(self) -> None:
        for extra in (
            {"round_trip_cost": "100"},
            {"available": True},
            {"model_id": "qwen3:4b"},
        ):
            with patch("freight_quote.api.evaluate_quote_workflow") as mock_wf:
                resp = self.client.post(
                    "/quotes/evaluate", json=_sample_payload(**extra)
                )
            self.assertEqual(resp.status_code, 422, f"Expected 422 for {extra}")
            mock_wf.assert_not_called()

    def test_ollama_error_returns_503_sanitized(self) -> None:
        def stub_error(req: QuoteRequest) -> QuoteEvaluationResult:
            return QuoteEvaluationResult(
                status="error",
                recommendation="Needs review",
                approval_allowed=False,
                terms=QuoteTerms(
                    origin=req.origin,
                    destination=req.destination,
                    weekly_frequency=req.weekly_frequency,
                    delivery_window=req.delivery_window,
                    return_load_confirmed=req.return_load_confirmed,
                    return_load_assumption="Confirmed return load deducted from round-trip cost",
                ),
                supporting_evidence=SupportingEvidence(
                    validation_issues=["INTERNAL SECRET ConnectionRefusedError: 127.0.0.1:11434"]
                ),
                currency="USD",
                error="INTERNAL SECRET ConnectionRefusedError: 127.0.0.1:11434",
                elapsed_ms=5.0,
            )

        with patch("freight_quote.api.evaluate_quote_workflow", side_effect=stub_error):
            resp = self.client.post("/quotes/evaluate", json=_sample_payload())

        self.assertEqual(resp.status_code, 503)
        body = resp.json()
        self.assertEqual(body["status"], "error")
        self.assertEqual(body["recommendation"], "Needs review")
        self.assertFalse(body["approval_allowed"])
        self.assertEqual(body["error"], SANITIZED_SERVICE_ERROR)
        self.assertNotIn("INTERNAL SECRET", resp.text)

    def test_needs_review_returns_200_without_approval(self) -> None:
        def stub_review(req: QuoteRequest) -> QuoteEvaluationResult:
            return QuoteEvaluationResult(
                status="needs_review",
                recommendation="Needs review",
                approval_allowed=False,
                terms=QuoteTerms(
                    origin=req.origin,
                    destination=req.destination,
                    weekly_frequency=req.weekly_frequency,
                    delivery_window=req.delivery_window,
                    return_load_confirmed=req.return_load_confirmed,
                    return_load_assumption="Confirmed return load deducted from round-trip cost",
                ),
                supporting_evidence=SupportingEvidence(
                    validation_issues=["Missing required tool call: get_route_costs."]
                ),
                currency="USD",
                elapsed_ms=8.0,
            )

        with patch("freight_quote.api.evaluate_quote_workflow", side_effect=stub_review):
            resp = self.client.post("/quotes/evaluate", json=_sample_payload())

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["recommendation"], "Needs review")
        self.assertFalse(body["approval_allowed"])


if __name__ == "__main__":
    unittest.main()
