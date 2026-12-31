"""Terminal demo entry point for the freight quoting workflow."""

from __future__ import annotations

import argparse
from decimal import Decimal
import json
import logging
from pathlib import Path
import sys

from pydantic import ValidationError

from freight_quote.tools import load_default_request
from freight_quote.workflow import (
    DEFAULT_MODEL_ID,
    DEFAULT_OLLAMA_HOST,
    evaluate_quote_workflow,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the local freight quoting workflow from the terminal."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Path to a quote request JSON file (defaults to data/quote_request.json).",
    )
    parser.add_argument(
        "--price",
        type=str,
        default=None,
        help="Override outbound_price (USD).",
    )
    parser.add_argument(
        "--no-return-load",
        action="store_true",
        help="Override return_load_confirmed to false.",
    )
    parser.add_argument(
        "--delivery-window",
        type=str,
        default=None,
        help="Override delivery_window.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL_ID,
        help=f"Ollama model ID (default: {DEFAULT_MODEL_ID}).",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=DEFAULT_OLLAMA_HOST,
        help=f"Ollama host URL (default: {DEFAULT_OLLAMA_HOST}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the full validated result as JSON.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s %(message)s",
    )
    args = parse_args(argv)

    try:
        request = load_default_request(args.file)
        updates: dict[str, object] = {}
        if args.price is not None:
            updates["outbound_price"] = Decimal(args.price)
        if args.no_return_load:
            updates["return_load_confirmed"] = False
        if args.delivery_window is not None:
            updates["delivery_window"] = args.delivery_window
        if updates:
            request = request.model_copy(update=updates)
            request = request.__class__.model_validate(request.model_dump())
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        print(f"VALIDATION ERROR: {exc}", file=sys.stderr)
        return 2

    result = evaluate_quote_workflow(
        request,
        model_id=args.model,
        host=args.host,
    )

    if args.json:
        print(result.model_dump_json(indent=2))
    else:
        print("=== Freight Quote Evaluation ===")
        print(f"Status:          {result.status}")
        print(f"Recommendation:  {result.recommendation}")
        print(f"Approval Ready:  {result.approval_allowed}")
        print(f"Route:           {result.terms.origin} -> {result.terms.destination}")
        print(f"Delivery Window: {result.terms.delivery_window}")
        print(f"Frequency:       {result.terms.weekly_frequency}x / week")
        print(f"Return Load:     {result.terms.return_load_assumption}")
        if result.price is not None:
            print(f"Outbound Price:  ${result.price} {result.currency}")
            print(f"Net Route Cost:  ${result.net_cost} {result.currency}")
            print(f"Margin on Quote: {result.margin_percent_display}% (floor {result.margin_floor * 100:.0f}%)")
            print(f"Minimum Quote:   ${result.minimum_price} {result.currency}")
            print(f"Feasible:        {result.feasibility}")
        print(f"Elapsed Time:    {result.elapsed_ms:.2f} ms")
        print("\n--- Tool Calls ---")
        for call in result.supporting_evidence.tool_calls:
            print(
                f"- {call.tool_name} [{call.outcome}] ({call.elapsed_ms:.2f} ms) args={json.dumps(call.arguments)}"
            )
            if call.error:
                print(f"  error: {call.error}")
        if result.supporting_evidence.validation_issues:
            print("\n--- Validation Issues ---")
            for issue in result.supporting_evidence.validation_issues:
                print(f"- {issue}")
        if result.error:
            print(f"\nError: {result.error}")
        if result.agent_explanation:
            print("\n--- Agent Explanation (separate from decision) ---")
            print(result.agent_explanation)

    return 0 if result.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
