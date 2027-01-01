# LaneSignal

A local freight-quoting demo for pricing managers reviewing a single lane quote. It checks fleet availability, pulls server-side route costs, evaluates margin against a floor, and recommends **Ready for approval**, **Reprice required**, **Decline**, or **Needs review**.

The core engineering decision is **where the model stops**: one local Strands agent (`qwen2.5:3b` via Ollama) calls three read-only tools and writes a short explanation, while deterministic `Decimal` rules in Python own feasibility, net cost, margin, minimum price, and approval eligibility.

## Recorded Demo (~1m07s)

Download or open the local recording: [docs/lanesignal-demo.mp4](docs/lanesignal-demo.mp4) (`~1.5 MB` MP4 file link — not an inline player).

All routes, fleet counts, delivery windows, costs, and return-load figures in [`data/`](data/) are fictional demo data. No bid is ever sent or persisted.

The recording walks through the live `qwen2.5:3b` workflow:

1. **Baseline (`Chicago, IL → Atlanta, GA`, `Mon 06:00-10:00`, confirmed return):** Evaluates `$1,500.00` (`$150.00` return credit, `$1,200.00` net cost, `20.00%` margin vs. `15%` floor) as **Ready for approval**.
2. **Return load removed:** Unchecks **Return load confirmed** — margin drops to `10.00%` (**Reprice required**) and the server calculates a **`$1,589`** whole-dollar minimum quote.
3. **Apply minimum and approve locally:** Clicks **Apply $1,589 minimum** (`15.04%` margin, **Ready for approval**) and clicks **Approve locally** (`"Approved locally (demo only — no bid sent)"`).
4. **Inspect evidence (`Why this quote?`):** Expands the panel showing the separate agent explanation, fleet availability evidence, server route cost evidence, and the timed tool execution log.

## How It Works

```mermaid
flowchart LR
  UI["React + Vite UI (frontend/src/App.jsx)"] -->|"POST /quotes/evaluate"| API["FastAPI (freight_quote/api.py)"]
  API -->|"QuoteRequest (extra=forbid)"| Agent["Strands Agent (qwen2.5:3b, loopback Ollama)"]
  Agent -->|"3 tools: fleet, costs, evaluate"| Verify["verify_tool_evidence()"]
  Verify -->|"Cross-checks"| Rules["freight_quote/pricing.py (Decimal rules)"]
  Verify -->|"Structured result + separate prose"| UI
```

- **Server-owned evidence:** Route costs (`data/route_costs.json`) and fleet records (`data/fleet.json`) stay on the server. `QuoteRequest` uses `extra="forbid"`, rejecting client-supplied costs, availability, or model IDs with HTTP `422` before the workflow runs.
- **Three local tools:** [`freight_quote/tools.py`](freight_quote/tools.py) exposes `check_fleet_availability`, `get_route_costs`, and `evaluate_quote` bound to a per-request audit log (`ToolCallRecord`).
- **Separate decision and prose:** [`freight_quote/workflow.py`](freight_quote/workflow.py) returns `recommendation`, `approval_allowed`, costs, margin, and `feasibility` separately from `agent_explanation`. The UI derives badges, controls, and verified decline/review reasons strictly from the structured fields.

## Engineering Decisions & Guardrails

- **The model orchestrates and explains; Python owns the decision:** The agent invokes the three tools with the request values and generates `agent_explanation`, while `verify_tool_evidence()` in [`freight_quote/workflow.py`](freight_quote/workflow.py) verifies every tool call's arguments, outputs, and alignment with `evaluate_quote_rules()` in [`freight_quote/pricing.py`](freight_quote/pricing.py). *Tradeoff:* every evaluation pays local model inference latency and maintains strict schema verification, in exchange for preventing hallucinated prose, wrong tool arguments, or tampered tool outputs from unlocking approval.
- **Fail-closed error handling:** If any required tool call is missing, fails, mismatches the request, or disagrees with `pricing.py`, the workflow returns `status="needs_review"`, `recommendation="Needs review"`, and `approval_allowed=false` (HTTP `200`). If Ollama is unreachable, errors, or times out, [`freight_quote/api.py`](freight_quote/api.py) returns HTTP `503` with a sanitized message, `approval_allowed=false`, and `agent_explanation=null`. For infeasible declines and `needs_review` outcomes, **Why this quote?** displays verified evidence summaries instead of raw agent prose.
- **Exact `Decimal` comparisons before display rounding:** [`freight_quote/pricing.py`](freight_quote/pricing.py) evaluates `margin_ratio >= margin_floor` before rounding `margin_percent_display` to two decimals and rounds minimum whole-dollar quotes up with `ROUND_CEILING`. With no return load (`$1,350.00` net cost) and a `15%` floor, `$1,588` yields `14.99%` and fails, while `$1,589` yields `15.04%` and passes. *Tradeoff:* exact decimal strings require explicit UI formatting, and whole-dollar ceiling rounding can quote slightly above the exact floor.
- **No stale approvals:** Editing any input immediately clears **Approved locally** / **Declined locally**, marks the displayed quote **Out of date**, and disables approval until re-evaluated. **Reset demo** cancels any in-flight request and reloads [`data/quote_request.json`](data/quote_request.json).

## Setup & Running Locally

Requires **Python 3.12** ([`.python-version`](.python-version): `3.12.10`), **Node.js 24** / **npm**, and local **Ollama** with `qwen2.5:3b` pulled.

### 1. Python environment

```bash
python3.12 -m venv .venv
# On Homebrew macOS if python3.12 is not on PATH:
# /opt/homebrew/bin/python3.12 -m venv .venv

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

### 4. Start the three local services (separate terminals)

1. **Ollama** (`http://127.0.0.1:11434`): ensure Ollama is running (`ollama serve` if needed).
2. **FastAPI** (`http://127.0.0.1:8000`, interactive docs at `/docs`):
   ```bash
   source .venv/bin/activate
   python -m uvicorn freight_quote.api:app --host 127.0.0.1 --port 8000
   ```
3. **React + Vite** (`http://127.0.0.1:5173`, proxies `/quotes` to `http://127.0.0.1:8000`):
   ```bash
   cd frontend
   npm run dev
   ```

Press `Ctrl+C` in the FastAPI and Vite terminals to stop them. Click **Reset demo** in the UI to return to the starter fixture without auto-evaluating.

## Automated Tests

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Runs **21 tests** with no Ollama required (agent runner is stubbed):

- [`tests/test_pricing.py`](tests/test_pricing.py) — confirmed return load, missing return load, `$1,588` / `$1,589` boundary, infeasible delivery window, `ROUND_CEILING` minimum quote, and route/window mismatch errors.
- [`tests/test_workflow.py`](tests/test_workflow.py) — pre-model validation, prose-vs-decision separation, missing tool calls, mismatched return-load scenario, tampered tool output, and Ollama connection failure handling.
- [`tests/test_api.py`](tests/test_api.py) — `/quotes/demo-request`, `/quotes/evaluate` contracts, `422` rejection of missing or disallowed extra fields, `needs_review` (`200`), and sanitized `503` errors.

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the backend test suite and `npm ci && npm run build` inside `frontend/`.

## CLI Demo

```bash
source .venv/bin/activate
python -m freight_quote.cli
python -m freight_quote.cli --no-return-load
python -m freight_quote.cli --no-return-load --price 1588
python -m freight_quote.cli --no-return-load --price 1589
```

Flags: `--file`, `--price`, `--no-return-load`, `--delivery-window`, `--model` (default: `qwen2.5:3b`), `--host` (default: `http://127.0.0.1:11434`), and `--json`.

## API Summary

| Endpoint | Purpose |
| :--- | :--- |
| `GET /quotes/demo-request` | Returns the validated starter fixture from [`data/quote_request.json`](data/quote_request.json) |
| `POST /quotes/evaluate` | Validates `QuoteRequest` (`extra="forbid"` → `422`) and runs the workflow. Returns `200` for valid decisions (`Ready for approval`, `Reprice required`, `Decline`) and evidence failures (`status="needs_review"`, `approval_allowed=false`), or `503` on Ollama/agent errors (sanitized message, `approval_allowed=false`). |

Serialization conventions for `POST /quotes/evaluate`:
- **Money fields** (`price`, `net_cost`, `minimum_price`): USD decimal strings (e.g., `"1500.00"`, `"1200.00"`, `"1589"`).
- **`margin` / `margin_floor`:** fractional decimal strings (`"0.2"` = 20%, `"0.15"` = 15%).
- **`margin_percent_display`:** rounded percentage string for display only (`"20.00"`).

## Known Limitations

- **Fictional fixture coverage:** [`data/route_costs.json`](data/route_costs.json) only defines `Chicago, IL → Atlanta, GA`, and [`data/fleet.json`](data/fleet.json) only defines `Mon 06:00-10:00` and `Sun 02:00-04:00`. Any other lane or window returns **Needs review**.
- **No persistence or dispatch:** **Approve locally** and **Decline** update React state only.
- **Requires local Ollama:** Every evaluation invokes the Strands agent against `http://127.0.0.1:11434`; there is no deterministic bypass mode when Ollama is unavailable.
- **API model is fixed:** The FastAPI endpoint always uses `qwen2.5:3b`; only [`freight_quote/cli.py`](freight_quote/cli.py) accepts `--model` and `--host`.
- **Single currency:** Only `USD` is supported.
- **No automated frontend tests:** CI checks `npm run build`, while `unittest` covers the Python backend.

## Troubleshooting

- **Slow first evaluation:** The initial `qwen2.5:3b` call loads the model into memory. Warm it once with `ollama run qwen2.5:3b "Hi"` before demoing.
- **Code changes not showing in API responses:** Restart `uvicorn` if started without `--reload`.
- **Alternative `qwen3` models:** [`freight_quote/workflow.py`](freight_quote/workflow.py) passes `think: False` for `qwen3*` models to reduce reasoning overhead, but `qwen2.5:3b` remains the default.

## Verified Versions

- **Python:** `3.12.10` ([`.python-version`](.python-version)) · **Deps:** `strands-agents[ollama]==1.72.0`, `pydantic==2.14.4`, `fastapi[standard]==0.170.9`
- **Node / npm:** `v24.1.0` / `11.3.0` · **Frontend:** React `^19.0.0`, Vite `^6.2.0` (`6.4.6` built locally)
- **Default model:** `qwen2.5:3b`
