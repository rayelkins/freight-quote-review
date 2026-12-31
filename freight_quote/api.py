"""Local FastAPI service exposing the verified freight quoting workflow.

Serialization contract for POST /quotes/evaluate:
- Monetary fields (`price`, `net_cost`, `minimum_price`, and nested cost/credit
  fields inside `supporting_evidence`) are serialized as decimal strings in USD
  (for example, "1500.00", "1200.00", "1412") to avoid floating-point drift.
- `margin` and `margin_floor` are serialized as fractional decimal strings
  (for example, "0.2" means 20%, "0.15" means 15%).
- `margin_percent_display` is a rounded percentage decimal string for display
  only (for example, "20.00" means 20.00%). Business comparisons in pricing.py
  always use the exact unrounded fraction before display rounding.
- `terms` separates `weekly_frequency` (integer) from `delivery_window` (string).
- `agent_explanation` is returned separately from validated decision fields.

HTTP status contract:
- 422 Unprocessable Entity: invalid/missing input or disallowed extra fields
  (rejected by Pydantic before invoking the workflow or model).
- 200 OK: valid business evaluation (`Ready for approval`, `Reprice required`,
  `Decline`) OR evidence validation failure (`status="needs_review"`,
  `recommendation="Needs review"`, `approval_allowed=false`).
- 503 Service Unavailable: Ollama or agent evaluation error (`status="error"`,
  `recommendation="Needs review"`, `approval_allowed=false`) with a sanitized
  error message and no approval-ready quote.

Evaluation never approves or sends a bid.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from freight_quote.schemas import QuoteEvaluationResult, QuoteRequest
from freight_quote.tools import load_default_request
from freight_quote.workflow import DEFAULT_MODEL_ID, evaluate_quote_workflow

logger = logging.getLogger("freight_quote.api")

SANITIZED_SERVICE_ERROR = (
    "Quote evaluation service is unavailable or timed out. "
    "No approval-ready quote was produced."
)

app = FastAPI(
    title="Freight Quote Demo API",
    version="0.1.0",
    description=(
        "Local freight pricing desk API backed by deterministic Decimal rules "
        f"and one Strands agent using server default model `{DEFAULT_MODEL_ID}`."
    ),
)


@app.get("/quotes/demo-request", response_model=QuoteRequest)
def get_demo_request() -> QuoteRequest:
    """Return the validated demo fixture used by the CLI."""
    return load_default_request()


@app.post(
    "/quotes/evaluate",
    response_model=QuoteEvaluationResult,
    responses={
        503: {
            "model": QuoteEvaluationResult,
            "description": (
                "Ollama or agent failure. Returns a sanitized error with "
                "recommendation='Needs review' and approval_allowed=false."
            ),
        }
    },
)
def evaluate_quote_endpoint(request: QuoteRequest) -> QuoteEvaluationResult | JSONResponse:
    """Validate the structured quote request and run the shared quoting workflow.

    Client-supplied costs, fleet availability, and model IDs are rejected by
    QuoteRequest (extra='forbid') with HTTP 422 before the workflow runs.
    """
    result = evaluate_quote_workflow(request)

    if result.status == "error":
        # Raw exception text is already logged server-side in workflow.py;
        # strip it before returning to HTTP clients.
        logger.error("api_evaluate=error recommendation=%s", result.recommendation)
        sanitized_evidence = result.supporting_evidence.model_copy(
            update={"validation_issues": [SANITIZED_SERVICE_ERROR]}
        )
        sanitized = result.model_copy(
            update={
                "error": SANITIZED_SERVICE_ERROR,
                "supporting_evidence": sanitized_evidence,
                "approval_allowed": False,
                "recommendation": "Needs review",
                "agent_explanation": None,
            }
        )
        return JSONResponse(status_code=503, content=sanitized.model_dump(mode="json"))

    return result
