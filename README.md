# LaneSignal

A local freight-quoting demo that checks whether a quote is ready for approval, needs repricing, or should be declined.

## Recorded demo (~1m29s)

Download or open the local recording: [docs/lanesignal-demo.mp4](docs/lanesignal-demo.mp4) (`1440×1000`, ~3.9 MB — recording file link, not an inline player).

All routes, fleet counts, delivery windows, costs, and return-load figures in `data/*.json` are fictional demo data, and no bid is ever sent or persisted.

The recording walks through four beats:

1. **Baseline (`Chicago, IL → Atlanta, GA`, `Mon 06:00-10:00`, confirmed return):** Evaluates `$1,500.00` (`$150.00` return credit, `$1,200.00` net cost, `20.00%` margin vs. `15%` floor) as **Ready for approval**.
2. **Reprice and local approval:** Unchecks **Return load confirmed** (drops to `10.00%`, **Reprice required**, `$1,589` minimum), clicks **Apply $1,589 minimum** (`15.04%`, **Ready for approval**), clicks **Approve locally**, and expands **Why this quote?**.
3. **Unconfigured lane (`Minneapolis, MN → Jacksonville, FL`):** Missing fleet and route-cost records trigger fail-closed **Needs review** beside the green **Baseline quote** anchor, with disabled approval and the verified tool-evidence summary.
4. **Unavailable window (`Chicago, IL → Atlanta, GA`, `Sun 02:00-04:00`):** Zero available trucks produces **Decline** with the highlighted **Delivery feasibility: Infeasible** row, disabled approval, and the verified fleet-availability reason even though margin clears the floor at `20.00%`.

## How it works

1. The React + Vite UI submits quote inputs (route, weekly frequency, delivery window, outbound price, return-load toggle, margin floor) to FastAPI (`POST /quotes/evaluate`). Server-side route costs and fleet records stay in `data/*.json` and are rejected if sent by the client.
2. One Strands agent backed by local Ollama (`qwen2.5:3b`) invokes three local tools (`check_fleet_availability`, `get_route_costs`, `evaluate_quote`).
3. `freight_quote/workflow.py` verifies every tool call's arguments and outputs against the validated request and deterministic `Decimal` rules in `freight_quote/pricing.py`.
4. The server returns structured decision fields (`recommendation`, `approval_allowed`, validated costs, margin, feasibility) separately from model commentary (`agent_explanation`). The UI derives its badges, controls, and verified decline/review reasons strictly from the structured fields.

## Features

- **Side-by-side comparison & margin scale:** Keeps the first confirmed return-load evaluation as **Baseline quote** alongside **Current scenario**, with a visual margin scale against the floor, a cost-delta strip (`Return-load credit` / `Net route cost`), and a previous-scenario reference strip after repricing.
- **Apply the minimum quote:** When a quote is **Reprice required**, **Apply $1,589 minimum** updates the outbound price to the server-calculated whole-dollar floor (`ROUND_CEILING`) and re-evaluates immediately.
- **Inspect evidence (`Why this quote?`):** Expandable `<details>` panel with inline hint (*"Agent explanation, fleet and cost evidence, and tool log"*), showing fleet availability, server route costs, and the timed tool execution log.
- **`Needs review` vs. `Decline`:**
  - **`Needs review`** means required server evidence is missing, invalid, or mismatched (for example, an unconfigured route). Costs and margin display `—`, approval is disabled, and **Why this quote?** displays **Verified reason (from tool evidence check)** with the issue count.
  - **`Decline`** means valid evidence proves the request is **Infeasible** (for example, `0` available trucks for `Sun 02:00-04:00`). Delivery feasibility is highlighted in red, approval is disabled even when margin passes (`20.00%`), and **Why this quote?** displays **Verified reason (from fleet availability evidence)** instead of raw agent commentary.
- **Local-only approval:** **Approve locally** and **Decline** update React state only. Editing any input immediately clears approval and marks the quote **Out of date**. **Reset demo** reloads the starter fixture and cancels any in-flight evaluation.

## From proof of concept to production

This demo uses fictional data and keeps approvals local. A production rollout would start with one narrowly scoped workflow and expand only after it meets agreed quality and safety criteria.

1. **Define the workflow and its limits.** Identify the users, what a successful outcome looks like, and which decisions or actions require human approval. Specify what happens when evidence is missing, stale, or conflicting.
2. **Connect trusted systems.** Replace fixtures with authoritative data sources. Validate inputs and tool results, limit access to what the workflow needs, and keep decision rules and permissions outside the model. Use the model to explain verified results, not override them.
3. **Test and operate it.** Evaluate representative cases and failure modes before launch. Track decision quality, latency, cost, and failures. Maintain an audit trail and define who handles incidents, manual fallback, and rollback.
4. **Roll out gradually.** Start in shadow mode (run without taking action), compare results with the existing process, then pilot with a small group. Expand only when the evidence supports it.

## Setup & running locally

### 1. Python environment (Python 3.12)

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

### 2. Ollama model

```bash
ollama pull qwen2.5:3b
ollama run qwen2.5:3b "Hi"   # warm once before demoing
```

### 3. Frontend dependencies

```bash
cd frontend
npm ci
npm run build
cd ..
```

### 4. Start the 3 local services (separate terminals)

1. **Ollama** (`127.0.0.1:11434`): ensure the app/service is running (`ollama serve` if needed).
2. **FastAPI** (`http://127.0.0.1:8000`, docs at `/docs`):
   ```bash
   source .venv/bin/activate
   python -m uvicorn freight_quote.api:app --host 127.0.0.1 --port 8000
   ```
3. **React + Vite** (`http://127.0.0.1:5173`, proxies `/quotes/*` to `http://127.0.0.1:8000`):
   ```bash
   cd frontend
   npm run dev -- --host 127.0.0.1 --port 5173
   ```

Press `Ctrl+C` in the FastAPI and Vite terminals to stop them. Click **Reset demo** in the UI to return to the starter fixture without auto-evaluating.

## Automated tests

Uses Python's built-in `unittest` (no Ollama required):

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
```

## CLI demo

```bash
source .venv/bin/activate
python -m freight_quote.cli
python -m freight_quote.cli --no-return-load
python -m freight_quote.cli --no-return-load --price 1588
python -m freight_quote.cli --no-return-load --price 1589
```

Override the model with `--model` (defaults to `qwen2.5:3b`).

## API summary

- `GET /quotes/demo-request` — returns the validated starter fixture from `data/quote_request.json`.
- `POST /quotes/evaluate` — accepts `QuoteRequest` (`extra="forbid"` rejects client-supplied costs, fleet availability, or model IDs with HTTP `422` before calling the workflow).
  - **Money fields** (`price`, `net_cost`, `minimum_price`): USD decimal strings (e.g., `"1500.00"`, `"1350.00"`, `"1589"`).
  - **`margin` / `margin_floor`:** fractional decimal strings (`"0.2"` = 20%, `"0.15"` = 15%).
  - **`margin_percent_display`:** rounded percentage string for display (`"20.00"`).
  - **Status codes:** `422` invalid input; `200` decision (`Ready for approval`, `Reprice required`, `Decline`) or evidence check failure (`status="needs_review"`, `approval_allowed=false`); `503` Ollama/agent error (sanitized message, `approval_allowed=false`).

## Troubleshooting

- **Slow first evaluation:** The initial `qwen2.5:3b` call loads the model into memory. Warm it once before presenting so subsequent evaluations finish in ~7–11s.
- **Slow `qwen3:4b` runs:** `qwen2.5:3b` is the default because `qwen3:4b` emits lengthy reasoning tokens per tool call on local Ollama.
- **Code changes not showing in API responses:** Restart `uvicorn` if it was started without `--reload`.
- **Sandboxed localhost errors:** Run the app from your normal macOS terminal if an automated sandbox blocks `127.0.0.1:11434`.

## Tested versions

- **Python:** `3.12.10` (`.python-version`) · **Deps:** `strands-agents[ollama]==1.72.0`, `pydantic==2.14.4`, `fastapi[standard]==0.170.9`
- **Node / npm:** `v24.1.0` / `11.3.0` · **Frontend:** React `19`, Vite `6`
- **Ollama:** `0.40.26` · **Default model:** `qwen2.5:3b`
