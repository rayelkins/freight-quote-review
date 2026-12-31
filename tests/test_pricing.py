"""Deterministic unit tests for pricing.py. No Ollama or Strands required."""

from __future__ import annotations

from decimal import Decimal
import unittest

from freight_quote.pricing import calculate_minimum_quote, evaluate_quote_rules
from freight_quote.schemas import FleetAvailability, QuoteRequest, RouteCosts


class PricingRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fleet_available = FleetAvailability(
            origin="Chicago, IL",
            destination="Atlanta, GA",
            delivery_window="Mon 06:00-10:00",
            available=True,
            available_trucks=2,
            notes="Dedicated team available.",
        )
        self.fleet_unavailable = FleetAvailability(
            origin="Chicago, IL",
            destination="Atlanta, GA",
            delivery_window="Sun 02:00-04:00",
            available=False,
            available_trucks=0,
            notes="No trucks for Sunday window.",
        )
        self.route_costs = RouteCosts(
            origin="Chicago, IL",
            destination="Atlanta, GA",
            round_trip_cost=Decimal("1350"),
            confirmed_return_load_revenue=Decimal("150"),
            currency="USD",
        )

    def _make_request(
        self,
        *,
        outbound_price: str = "1500",
        return_load_confirmed: bool = True,
        delivery_window: str = "Mon 06:00-10:00",
    ) -> QuoteRequest:
        return QuoteRequest(
            origin="Chicago, IL",
            destination="Atlanta, GA",
            weekly_frequency=1,
            delivery_window=delivery_window,
            outbound_price=Decimal(outbound_price),
            return_load_confirmed=return_load_confirmed,
            margin_floor=Decimal("0.15"),
            currency="USD",
        )

    def test_confirmed_return_load_is_ready_for_approval(self) -> None:
        result = evaluate_quote_rules(
            self._make_request(outbound_price="1500", return_load_confirmed=True),
            self.fleet_available,
            self.route_costs,
        )
        self.assertEqual(result.net_route_cost, Decimal("1200.00"))
        self.assertEqual(result.return_load_credit, Decimal("150.00"))
        self.assertEqual(result.margin_on_outbound_quote, Decimal("0.2"))
        self.assertEqual(result.margin_percent_display, Decimal("20.00"))
        self.assertTrue(result.meets_margin_floor)
        self.assertTrue(result.feasible)
        self.assertEqual(result.recommendation, "Ready for approval")

    def test_no_return_load_requires_reprice_at_1500(self) -> None:
        result = evaluate_quote_rules(
            self._make_request(outbound_price="1500", return_load_confirmed=False),
            self.fleet_available,
            self.route_costs,
        )
        self.assertEqual(result.net_route_cost, Decimal("1350.00"))
        self.assertEqual(result.return_load_credit, Decimal("0.00"))
        self.assertEqual(result.margin_on_outbound_quote, Decimal("0.1"))
        self.assertEqual(result.margin_percent_display, Decimal("10.00"))
        self.assertEqual(result.minimum_price, Decimal("1589"))
        self.assertFalse(result.meets_margin_floor)
        self.assertEqual(result.recommendation, "Reprice required")

    def test_minimum_price_boundary_1588_fails_and_1589_passes(self) -> None:
        below = evaluate_quote_rules(
            self._make_request(outbound_price="1588", return_load_confirmed=False),
            self.fleet_available,
            self.route_costs,
        )
        self.assertFalse(below.meets_margin_floor)
        self.assertLess(below.margin_on_outbound_quote, Decimal("0.15"))
        self.assertEqual(below.margin_percent_display, Decimal("14.99"))
        self.assertEqual(below.recommendation, "Reprice required")

        at_min = evaluate_quote_rules(
            self._make_request(outbound_price="1589", return_load_confirmed=False),
            self.fleet_available,
            self.route_costs,
        )
        self.assertTrue(at_min.meets_margin_floor)
        self.assertGreaterEqual(at_min.margin_on_outbound_quote, Decimal("0.15"))
        self.assertEqual(at_min.margin_percent_display, Decimal("15.04"))
        self.assertEqual(at_min.recommendation, "Ready for approval")

    def test_infeasible_delivery_window_declines_regardless_of_price(self) -> None:
        result = evaluate_quote_rules(
            self._make_request(
                outbound_price="5000",
                return_load_confirmed=True,
                delivery_window="Sun 02:00-04:00",
            ),
            self.fleet_unavailable,
            self.route_costs,
        )
        self.assertFalse(result.feasible)
        self.assertTrue(result.meets_margin_floor)
        self.assertEqual(result.recommendation, "Decline")

    def test_calculate_minimum_quote_rounds_up_to_whole_dollar(self) -> None:
        self.assertEqual(
            calculate_minimum_quote(Decimal("1350"), Decimal("0.15")),
            Decimal("1589"),
        )
        self.assertEqual(
            calculate_minimum_quote(Decimal("1200"), Decimal("0.15")),
            Decimal("1412"),
        )

    def test_mismatched_route_raises(self) -> None:
        wrong_fleet = self.fleet_available.model_copy(update={"destination": "Miami, FL"})
        with self.assertRaises(ValueError):
            evaluate_quote_rules(
                self._make_request(),
                wrong_fleet,
                self.route_costs,
            )

    def test_mismatched_delivery_window_raises(self) -> None:
        wrong_fleet = self.fleet_available.model_copy(
            update={"delivery_window": "Tue 08:00-12:00"}
        )
        with self.assertRaises(ValueError):
            evaluate_quote_rules(
                self._make_request(),
                wrong_fleet,
                self.route_costs,
            )


if __name__ == "__main__":
    unittest.main()
