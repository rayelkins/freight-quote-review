import { useEffect, useRef, useState } from "react";

const CURRENCY_FMT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const WHOLE_USD_FMT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const FIELD_LABELS = {
  return_load_confirmed: "Return load confirmed",
  origin: "Origin",
  destination: "Destination",
  outbound_price: "Outbound price",
  weekly_frequency: "Weekly frequency",
  delivery_window: "Delivery window",
  margin_floor: "Margin floor",
};

const FIELD_ORDER = [
  "return_load_confirmed",
  "origin",
  "destination",
  "outbound_price",
  "weekly_frequency",
  "delivery_window",
  "margin_floor",
];

function formatValidationMessage(rawMsg) {
  const msg = String(rawMsg || "Enter a valid value.").trim();
  if (!msg) return "Enter a valid value.";
  return msg.endsWith(".") ? msg : `${msg}.`;
}

function formatUsd(value, { whole = false } = {}) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return String(value);
  return whole ? WHOLE_USD_FMT.format(numeric) : CURRENCY_FMT.format(numeric);
}

async function fetchDemoRequest(signal) {
  const res = await fetch("/quotes/demo-request", { signal });
  if (!res.ok) {
    throw new Error(`Could not load demo request (HTTP ${res.status})`);
  }
  const data = await res.json();
  return {
    origin: data.origin,
    destination: data.destination,
    weekly_frequency: data.weekly_frequency,
    delivery_window: data.delivery_window,
    outbound_price: String(data.outbound_price),
    return_load_confirmed: Boolean(data.return_load_confirmed),
    margin_floor: String(data.margin_floor),
    currency: data.currency || "USD",
  };
}

function formatFractionAsPercent(value) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return String(value);
  const pct = numeric * 100;
  return `${pct % 1 === 0 ? pct.toFixed(0) : pct.toFixed(2)}%`;
}

function formatDisplayPercent(value) {
  if (value === null || value === undefined || value === "") return "—";
  return `${value}%`;
}

function formatFrequency(count) {
  if (!count) return "—";
  return `${count}x / week`;
}

function routeShortLabel(place) {
  if (!place) return "—";
  const trimmed = String(place).trim();
  return trimmed.split(",")[0].trim() || trimmed;
}

function LaneSignalMark() {
  return (
    <svg
      className="brand-mark"
      width="18"
      height="18"
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
    >
      <path d="M2 6.5H18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <path
        d="M2 13.5H18"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeDasharray="3.2 2.8"
        opacity="0.72"
      />
    </svg>
  );
}

function RouteSchematic({ origin, destination, returnState, returnLabel }) {
  const from = routeShortLabel(origin);
  const to = routeShortLabel(destination);

  return (
    <div className={`route-schematic route-schematic-${returnState}`}>
      <div className="schematic-endpoints">
        <span className="schematic-node">{from}</span>
        <svg
          className="schematic-svg"
          viewBox="0 0 120 28"
          fill="none"
          aria-hidden="true"
        >
          <path d="M4 9H110" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          <path
            d="M105 4.5L112 9L105 13.5"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            className="schematic-return-line"
            d="M114 20H10"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeDasharray={returnState === "confirmed" ? "4 3" : "2.5 4"}
          />
          <path
            className="schematic-return-line"
            d="M14 16.5L8 20L14 23.5"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span className="schematic-node">{to}</span>
      </div>
      <span className="schematic-status">{returnLabel}</span>
    </div>
  );
}

function requestFingerprint(form) {
  if (!form) return "";
  return JSON.stringify({
    origin: form.origin.trim(),
    destination: form.destination.trim(),
    weekly_frequency: String(form.weekly_frequency).trim(),
    delivery_window: form.delivery_window.trim(),
    outbound_price: String(form.outbound_price).trim(),
    return_load_confirmed: Boolean(form.return_load_confirmed),
    margin_floor: String(form.margin_floor).trim(),
    currency: form.currency,
  });
}

function buildPayload(form) {
  const freqRaw = String(form.weekly_frequency).trim();
  return {
    origin: form.origin,
    destination: form.destination,
    weekly_frequency: freqRaw === "" ? "" : Number(freqRaw),
    delivery_window: form.delivery_window,
    outbound_price: String(form.outbound_price).trim(),
    return_load_confirmed: Boolean(form.return_load_confirmed),
    margin_floor: String(form.margin_floor).trim(),
    currency: form.currency || "USD",
  };
}

function statusToneClass(recommendation) {
  if (recommendation === "Ready for approval") return "status-ready";
  if (recommendation === "Reprice required") return "status-reprice";
  if (recommendation === "Decline") return "status-decline";
  return "status-review";
}

const MARGIN_SCALE_MAX = 30;

function clampPercent(value, max = MARGIN_SCALE_MAX) {
  const num = Number(value);
  if (!Number.isFinite(num)) return 0;
  return Math.max(0, Math.min(max, num));
}

function isOverScaleMax(value, max = MARGIN_SCALE_MAX) {
  const num = Number(value);
  return Number.isFinite(num) && num > max;
}

function MarginScale({ baseline, current }) {
  const active = current || baseline;
  if (!active || active.margin_percent_display === null) return null;

  const floorPct = Number(active.margin_floor) * 100;
  const toPosNum = (pct) =>
    Math.max(0, Math.min(100, (clampPercent(pct, MARGIN_SCALE_MAX) / MARGIN_SCALE_MAX) * 100));
  const labelStyle = (posNum) => ({
    left: `${posNum}%`,
    transform: `translateX(-${posNum}%)`,
  });

  const baselinePct = baseline?.margin_percent_display ?? null;
  const currentPct = current?.margin_percent_display ?? null;
  const activePct = currentPct ?? baselinePct;
  const showDrop =
    baselinePct !== null &&
    currentPct !== null &&
    Number(currentPct) !== Number(baselinePct);

  const isBelowFloor =
    currentPct !== null && Number.isFinite(floorPct) && Number(currentPct) < floorPct;

  const floorPos = toPosNum(floorPct);
  const currentPos = toPosNum(activePct);
  const baselinePos = baselinePct !== null ? toPosNum(baselinePct) : null;

  const currentOverMax = isOverScaleMax(activePct);
  const baselineOverMax = baselinePct !== null && isOverScaleMax(baselinePct);
  const floorOverMax = isOverScaleMax(floorPct);
  const anyOverMax = currentOverMax || baselineOverMax || floorOverMax;

  // Choose non-overlapping vertical lanes for baseline relative to current and floor.
  let baselineLane = "below";
  if (showDrop && baselinePos !== null) {
    const closeToCurrent = Math.abs(baselinePos - currentPos) < 22;
    const closeToFloor = Math.abs(baselinePos - floorPos) < 22;
    if (closeToCurrent) {
      baselineLane = closeToFloor ? "below-2" : "above";
    }
  }

  const scaleAriaLabel = [
    `Floor at ${formatFractionAsPercent(active.margin_floor)}`,
    `current margin ${activePct}%${currentOverMax ? " (above 30% scale maximum)" : ""}`,
  ].join(", ");

  const formatMarkerPct = (pct) =>
    isOverScaleMax(pct) ? `${MARGIN_SCALE_MAX}%+` : `${pct}%`;

  return (
    <div
      className={`margin-scale ${baselineLane === "below-2" ? "margin-scale-stacked" : ""}`.trim()}
      aria-label="Margin on outbound quote compared to floor"
    >
      <div className="margin-scale-header">
        <span className="scale-title">Margin on outbound quote vs floor</span>
        <span className="scale-meta mono">
          {showDrop
            ? `${baselinePct}% → ${currentPct}% (floor ${formatFractionAsPercent(active.margin_floor)})`
            : `${active.margin_percent_display}% (floor ${formatFractionAsPercent(active.margin_floor)})`}
        </span>
      </div>
      <div className="scale-track" role="img" aria-label={scaleAriaLabel}>
        <div
          className={`scale-fill ${isBelowFloor ? "scale-fill-below" : ""}`}
          style={{ width: `${currentPos}%` }}
        />
        <div
          className="scale-floor-line"
          style={{ left: `${floorPos}%` }}
        />
        <span
          className="scale-floor-label mono"
          style={labelStyle(floorPos)}
        >
          {floorOverMax ? `${MARGIN_SCALE_MAX}%+ floor` : `${formatFractionAsPercent(active.margin_floor)} floor`}
        </span>
        {baselinePct !== null && showDrop && (
          <>
            <div
              className="scale-marker scale-marker-baseline"
              style={{ left: `${baselinePos}%` }}
            />
            <span
              className={`scale-marker-tag scale-marker-tag-baseline mono scale-lane-${baselineLane}`}
              style={labelStyle(baselinePos)}
            >
              Base {formatMarkerPct(baselinePct)}
            </span>
          </>
        )}
        <div
          className={`scale-marker scale-marker-current ${isBelowFloor ? "scale-marker-below" : ""}`}
          style={{ left: `${currentPos}%` }}
        />
        <span
          className={`scale-marker-tag scale-marker-tag-current mono scale-lane-below ${isBelowFloor ? "scale-tag-below" : ""}`}
          style={labelStyle(currentPos)}
        >
          {formatMarkerPct(activePct)}
        </span>
        {anyOverMax && (
          <span className="scale-max-cap mono" title={`Scale capped at ${MARGIN_SCALE_MAX}%`}>
            Scale max {MARGIN_SCALE_MAX}%+
          </span>
        )}
      </div>
    </div>
  );
}

function QuoteCard({ title, subtitle, result, muted = false, stale = false, busy = false }) {
  if (!result) {
    return (
      <section className={`quote-card ${muted ? "quote-card-muted" : ""}`}>
        <div className="quote-card-head">
          <div>
            <h2>{title}</h2>
            <p className="card-subtitle">{subtitle}</p>
          </div>
          <span className="status-badge status-empty">Not evaluated</span>
        </div>
        <p className="empty-card-copy">
          Run an evaluation to populate validated cost, margin, and decision figures.
        </p>
      </section>
    );
  }

  const isRepriceCurrent =
    !muted && !stale && result.recommendation === "Reprice required";

  const isInfeasibleCurrent =
    !muted &&
    !stale &&
    result.status === "ok" &&
    result.recommendation === "Decline" &&
    result.feasibility === false;

  const returnAssumptionText =
    result.status === "needs_review" && typeof result.terms?.return_load_confirmed === "boolean"
      ? result.terms.return_load_confirmed
        ? "Confirmed return selected; no credit verified."
        : "Empty return selected; costs not verified."
      : result.terms?.return_load_assumption || "—";

  return (
    <section
      className={`quote-card ${muted ? "quote-card-muted" : ""} ${stale || busy ? "quote-card-stale" : ""} ${isRepriceCurrent && !busy ? "quote-card-reprice" : ""}`.trim()}
      aria-busy={busy || undefined}
    >
      <div className="quote-card-head">
        <div>
          <h2>{title}</h2>
          <p className="card-subtitle">{subtitle}</p>
        </div>
        <span className={`status-badge ${busy ? "status-pending" : stale ? "status-empty" : statusToneClass(result.recommendation)}`}>
          {busy ? "Updating…" : stale ? "Out of date" : result.recommendation}
        </span>
      </div>

      <dl className="metric-grid">
        <div className="metric-row">
          <dt>Outbound rate</dt>
          <dd className="mono metric-primary">{formatUsd(result.price)}</dd>
        </div>
        {result.supporting_evidence?.pricing?.return_load_credit !== undefined &&
          result.supporting_evidence?.pricing?.return_load_credit !== null && (
            <div className="metric-row">
              <dt>Return credit</dt>
              <dd className="mono">
                {formatUsd(result.supporting_evidence.pricing.return_load_credit)}
              </dd>
            </div>
          )}
        <div className="metric-row">
          <dt>Net route cost</dt>
          <dd className="mono">{formatUsd(result.net_cost)}</dd>
        </div>
        <div className="metric-row metric-row-margin">
          <dt>Margin on outbound quote</dt>
          <dd className="mono metric-primary">
            {formatDisplayPercent(result.margin_percent_display)}
          </dd>
        </div>
        <div className="metric-row">
          <dt>Margin floor</dt>
          <dd className="mono">{formatFractionAsPercent(result.margin_floor)}</dd>
        </div>
        <div className="metric-row metric-row-minimum">
          <dt>Minimum whole-dollar quote</dt>
          <dd className="mono">{formatUsd(result.minimum_price, { whole: true })}</dd>
        </div>
        <div className={`metric-row ${isInfeasibleCurrent ? "metric-row-infeasible" : ""}`.trim()}>
          <dt>Delivery feasibility</dt>
          <dd>
            {result.feasibility === true
              ? "Feasible"
              : result.feasibility === false
                ? "Infeasible"
                : "Needs review"}
          </dd>
        </div>
      </dl>

      <div className="terms-strip">
        <div>
          <span className="term-label">Frequency</span>
          <span className="term-value mono">{formatFrequency(result.terms?.weekly_frequency)}</span>
        </div>
        <div>
          <span className="term-label">Delivery window</span>
          <span className="term-value mono">{result.terms?.delivery_window || "—"}</span>
        </div>
        <div className="terms-span">
          <span className="term-label">Return-load assumption</span>
          <span className="term-value">{returnAssumptionText}</span>
        </div>
      </div>
    </section>
  );
}

export default function App() {
  const [form, setForm] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [pending, setPending] = useState(false);

  const [baselineResult, setBaselineResult] = useState(null);
  const [currentResult, setCurrentResult] = useState(null);
  const [currentFingerprint, setCurrentFingerprint] = useState("");
  const [previousRepriceRef, setPreviousRepriceRef] = useState(null);

  const [errorBanner, setErrorBanner] = useState(null); // { kind: 'validation'|'service'|'network'|'review', title, details }
  const [fieldErrors, setFieldErrors] = useState({});
  const [pendingFocusTarget, setPendingFocusTarget] = useState(null); // field id | 'error-summary' | null
  const [localDecision, setLocalDecision] = useState(null); // 'approved' | 'declined' | null
  const [statusAnnouncement, setStatusAnnouncement] = useState("");

  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const errorBannerRef = useRef(null);
  const announceTimerRef = useRef(null);

  function announceStatus(message) {
    if (announceTimerRef.current) {
      window.clearTimeout(announceTimerRef.current);
    }
    setStatusAnnouncement("");
    announceTimerRef.current = window.setTimeout(() => {
      setStatusAnnouncement(message);
    }, 50);
  }

  useEffect(() => {
    return () => {
      if (announceTimerRef.current) {
        window.clearTimeout(announceTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!pendingFocusTarget) return;
    if (pendingFocusTarget === "error-summary") {
      errorBannerRef.current?.focus();
    } else {
      document.getElementById(pendingFocusTarget)?.focus();
    }
    setPendingFocusTarget(null);
  }, [pendingFocusTarget, fieldErrors, errorBanner]);

  useEffect(() => {
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++requestSeqRef.current;
    fetchDemoRequest(controller.signal)
      .then((nextForm) => {
        if (seq !== requestSeqRef.current) return;
        setForm(nextForm);
      })
      .catch((err) => {
        if (err.name === "AbortError" || seq !== requestSeqRef.current) return;
        setLoadError(err.message || "Can't reach the quoting service to load the sample quote.");
      });
    return () => controller.abort();
  }, []);

  function updateField(name, value) {
    setForm((prev) => ({ ...prev, [name]: value }));
    // Any relevant input edit immediately clears local approval/decline.
    setLocalDecision(null);
    setFieldErrors((prev) => {
      if (!(name in prev)) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
    setErrorBanner((prev) => {
      if (!prev) return null;
      if (prev.kind === "validation" && prev.fields?.includes(name)) {
        const remainingFields = prev.fields.filter((f) => f !== name);
        const remainingDetails = prev.entries
          .filter((entry) => entry.field !== name)
          .map((entry) => entry.message);
        if (remainingDetails.length === 0) return null;
        return {
          ...prev,
          fields: remainingFields,
          entries: prev.entries.filter((entry) => entry.field !== name),
          details: remainingDetails,
        };
      }
      return null;
    });
  }

  async function handleResetDemo() {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    const seq = ++requestSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;

    setPending(false);
    setBaselineResult(null);
    setCurrentResult(null);
    setCurrentFingerprint("");
    setPreviousRepriceRef(null);
    setErrorBanner(null);
    setFieldErrors({});
    setPendingFocusTarget(null);
    setLoadError(null);
    setLocalDecision(null);
    announceStatus("Demo reset");

    try {
      const nextForm = await fetchDemoRequest(controller.signal);
      if (seq !== requestSeqRef.current) return;
      setForm(nextForm);
    } catch (err) {
      if (err.name === "AbortError" || seq !== requestSeqRef.current) return;
      setLoadError(err.message || "Can't reach the quoting service to load the sample quote.");
    }
  }

  async function runEvaluation(targetForm, { preservePreviousReprice = false } = {}) {
    if (!targetForm) return;

    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++requestSeqRef.current;
    const submittedFingerprint = requestFingerprint(targetForm);

    if (preservePreviousReprice && currentResult && currentResult.recommendation === "Reprice required") {
      setPreviousRepriceRef({
        price: currentResult.price,
        margin_percent_display: currentResult.margin_percent_display,
        recommendation: currentResult.recommendation,
      });
    }

    setPending(true);
    setErrorBanner(null);
    setFieldErrors({});
    setPendingFocusTarget(null);
    setLocalDecision(null);
    announceStatus("Evaluating quote");

    try {
      const response = await fetch("/quotes/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildPayload(targetForm)),
        signal: controller.signal,
      });

      if (seq !== requestSeqRef.current) return; // Ignore stale response.

      const body = await response.json().catch(() => null);

      if (seq !== requestSeqRef.current) return; // Ignore stale body after reset/new request.

      if (response.status === 422) {
        const nextFieldErrors = {};
        const entries = [];
        if (Array.isArray(body?.detail)) {
          for (const item of body.detail) {
            const locParts = Array.isArray(item?.loc)
              ? item.loc.filter((part) => part !== "body")
              : [];
            const fieldKey = locParts.length === 1 ? String(locParts[0]) : "";
            const msg = formatValidationMessage(item?.msg);
            if (fieldKey && Object.prototype.hasOwnProperty.call(FIELD_LABELS, fieldKey)) {
              if (!nextFieldErrors[fieldKey]) {
                nextFieldErrors[fieldKey] = msg;
                entries.push({
                  field: fieldKey,
                  message: `${FIELD_LABELS[fieldKey]}: ${msg}`,
                });
              }
            } else {
              entries.push({
                field: null,
                message: "Check your quote inputs and try again.",
              });
            }
          }
        }
        if (entries.length === 0) {
          entries.push({
            field: null,
            message: "One or more required fields are missing or invalid.",
          });
        }
        const matchedFields = FIELD_ORDER.filter((f) => f in nextFieldErrors);
        setFieldErrors(nextFieldErrors);
        setErrorBanner({
          kind: "validation",
          title: "Please fix the following before evaluating",
          details: entries.map((e) => e.message),
          fields: matchedFields,
          entries,
        });
        setPendingFocusTarget(matchedFields[0] || "error-summary");
        return;
      }

      if (response.status === 503 || !response.ok) {
        setErrorBanner({
          kind: "service",
          title: `Evaluation unavailable (HTTP ${response.status})`,
          details: [
            body?.error ||
            "Quote evaluation service is unavailable or timed out. No approval-ready quote was produced.",
          ],
        });
        announceStatus("Evaluation unavailable");
        return;
      }

      if (!body) {
        setErrorBanner({
          kind: "service",
          title: "Unexpected empty response",
          details: ["The quoting service returned an empty response. Approval remains disabled."],
        });
        announceStatus("Evaluation unavailable");
        return;
      }

      if (
        !baselineResult &&
        body.status === "ok" &&
        body.terms?.return_load_confirmed === true
      ) {
        setBaselineResult(body);
      }

      setCurrentResult(body);
      setCurrentFingerprint(submittedFingerprint);

      if (body.status === "needs_review") {
        setErrorBanner({
          kind: "review",
          title: "Needs review — couldn't verify quote details",
          details: body.supporting_evidence?.validation_issues || [
            "Required verification records did not match the current request.",
          ],
        });
        announceStatus("Needs review");
      } else if (body.status === "ok") {
        announceStatus(body.recommendation);
      }
    } catch (err) {
      if (err.name === "AbortError" || seq !== requestSeqRef.current) return;
      setErrorBanner({
        kind: "network",
        title: "Can't reach the quoting service",
        details: [
          err.message || "Can't reach the quoting service. Check your connection and try again.",
        ],
      });
      announceStatus("Evaluation unavailable");
    } finally {
      if (seq === requestSeqRef.current) {
        setPending(false);
      }
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (pending) return;
    runEvaluation(form);
  }

  function handleApplyMinimum() {
    if (pending || !currentResult?.minimum_price || !form) return;
    const nextForm = {
      ...form,
      outbound_price: String(currentResult.minimum_price),
    };
    setForm(nextForm);
    setLocalDecision(null);
    runEvaluation(nextForm, { preservePreviousReprice: true });
  }

  function handleToggleReturnLoad(checked) {
    if (!form) return;
    const nextForm = {
      ...form,
      return_load_confirmed: checked,
    };
    setForm(nextForm);
    setLocalDecision(null);
    setErrorBanner(null);
    setFieldErrors((prev) => {
      if (!("return_load_confirmed" in prev)) return prev;
      const next = { ...prev };
      delete next.return_load_confirmed;
      return next;
    });
    if (checked) {
      setPreviousRepriceRef(null);
    }
    runEvaluation(nextForm);
  }

  const latestMatchesForm =
    Boolean(form && currentResult) &&
    currentFingerprint === requestFingerprint(form);

  const canApprove =
    !pending &&
    !errorBanner &&
    latestMatchesForm &&
    currentResult?.status === "ok" &&
    currentResult?.approval_allowed === true;

  const canDecline =
    !pending &&
    latestMatchesForm &&
    Boolean(currentResult);

  const canApplyMinimum =
    !pending &&
    latestMatchesForm &&
    currentResult?.status === "ok" &&
    currentResult?.recommendation === "Reprice required" &&
    Boolean(currentResult?.minimum_price);

  const headerTerms = currentResult?.terms || baselineResult?.terms || form;
  const activeHeadlineResult = currentResult || baselineResult;

  const baselinePricing =
    baselineResult?.status === "ok" ? baselineResult.supporting_evidence?.pricing : null;
  const currentPricing =
    currentResult?.status === "ok" ? currentResult.supporting_evidence?.pricing : null;

  const hasCostEvidence =
    baselinePricing?.return_load_credit !== null &&
    baselinePricing?.return_load_credit !== undefined &&
    baselinePricing?.net_route_cost !== null &&
    baselinePricing?.net_route_cost !== undefined &&
    currentPricing?.return_load_credit !== null &&
    currentPricing?.return_load_credit !== undefined &&
    currentPricing?.net_route_cost !== null &&
    currentPricing?.net_route_cost !== undefined;

  const showCostDelta =
    hasCostEvidence &&
    (Number(baselinePricing.return_load_credit) !== Number(currentPricing.return_load_credit) ||
      Number(baselinePricing.net_route_cost) !== Number(currentPricing.net_route_cost));

  const hasVerifiedCurrent =
    !pending &&
    !errorBanner &&
    latestMatchesForm &&
    currentResult?.status === "ok";

  const returnLegState = hasVerifiedCurrent
    ? currentResult.terms?.return_load_confirmed
      ? "confirmed"
      : "empty"
    : "unverified";

  const approveHelperText = (() => {
    if (localDecision === "approved") {
      return "Approved locally — no bid was sent.";
    }
    if (localDecision === "declined") {
      return "Declined locally — no bid was sent.";
    }
    if (canApprove) {
      return "Local demo action only. Never sends or persists a bid.";
    }
    if (pending) {
      return "Evaluating quote… Actions unlock once the latest result arrives.";
    }
    if (!currentResult) {
      return "Run an evaluation to enable Approve and Decline.";
    }
    if (!latestMatchesForm) {
      return "Inputs changed — re-evaluate the quote to enable Approve and Decline.";
    }
    if (errorBanner || currentResult.status !== "ok") {
      return "Approval is locked until quote details are verified.";
    }
    if (currentResult.feasibility === false) {
      return "Approval is locked because delivery is not feasible for this window.";
    }
    if (currentResult.recommendation === "Reprice required") {
      return "Margin is below floor — apply the minimum quote or adjust price to approve.";
    }
    return "Approval is not available for the current quote.";
  })();

  const returnLegLabel =
    returnLegState === "confirmed"
      ? "Confirmed return"
      : returnLegState === "empty"
        ? "Empty return"
        : pending
          ? "Checking return…"
          : errorBanner
            ? "Unverified return"
            : currentResult && !latestMatchesForm
              ? "Out of date"
              : "Not yet verified";

  return (
    <div className="desk-shell">
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {statusAnnouncement}
      </div>

      <header className="desk-header">
        <div className="header-top-row">
          <div className="brand-lockup">
            <LaneSignalMark />
            <span className="brand-name">LaneSignal</span>
            <span className="brand-sep" aria-hidden="true">·</span>
            <span className="brand-descriptor">Freight Pricing Desk</span>
          </div>
          <span className="desk-meta mono">USD · Local demo</span>
        </div>

        <div className="header-main-row">
          <div className="route-block">
            <h1
              className="route-title"
              aria-label={
                headerTerms?.origin
                  ? `${headerTerms.origin} to ${headerTerms.destination}`
                  : "Loading route"
              }
            >
              {headerTerms?.origin || "Loading route"}
              <span className="route-arrow" aria-hidden="true"> → </span>
              {headerTerms?.destination || ""}
            </h1>
            <div className="route-specs">
              <span className="mono">{formatFrequency(headerTerms?.weekly_frequency)}</span>
              <span className="mono">{headerTerms?.delivery_window || "—"}</span>
            </div>
          </div>

          <RouteSchematic
            origin={headerTerms?.origin}
            destination={headerTerms?.destination}
            returnState={returnLegState}
            returnLabel={returnLegLabel}
          />

          <div className="header-decision">
            <span className="decision-caption">Current decision</span>
            {pending ? (
              <span className="status-badge status-pending">
                Evaluating quote…
              </span>
            ) : currentResult && !latestMatchesForm ? (
              <span className="status-badge status-header-muted">
                Out of date
              </span>
            ) : activeHeadlineResult ? (
              <span className={`status-badge ${statusToneClass(activeHeadlineResult.recommendation)}`}>
                {activeHeadlineResult.recommendation}
              </span>
            ) : (
              <span className="status-badge status-header-muted">Ready to evaluate</span>
            )}
            {localDecision && (
              <span className={`local-decision-note ${localDecision === "approved" ? "note-approved-dark" : "note-declined-dark"}`}>
                {localDecision === "approved"
                  ? "Approved locally (demo only — no bid sent)"
                  : "Declined locally (demo only)"}
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="desk-grid">
        <aside className="controls-panel" aria-label="Quote request inputs">
          <h2>Quote inputs</h2>
          <p className="panel-hint">
            Loaded from the sample quote. Route costs and fleet availability are verified automatically.
          </p>

          {form && (
            <form onSubmit={handleSubmit} noValidate className="quote-form" aria-busy={pending}>
              <div className={`scenario-control ${fieldErrors.return_load_confirmed ? "scenario-control-invalid" : ""}`.trim()}>
                <label className="checkbox-row" htmlFor="return_load_confirmed">
                  <input
                    id="return_load_confirmed"
                    name="return_load_confirmed"
                    type="checkbox"
                    checked={form.return_load_confirmed}
                    onChange={(e) => handleToggleReturnLoad(e.target.checked)}
                    aria-invalid={Boolean(fieldErrors.return_load_confirmed) || undefined}
                    aria-describedby={fieldErrors.return_load_confirmed ? "return_load_confirmed-error" : undefined}
                  />
                  <span>
                    <strong>Return load confirmed</strong>
                    <span className="checkbox-sub">
                      Deduct confirmed return-load revenue from round-trip cost
                    </span>
                    {fieldErrors.return_load_confirmed && (
                      <span className="field-error" id="return_load_confirmed-error">
                        {fieldErrors.return_load_confirmed}
                      </span>
                    )}
                  </span>
                </label>
              </div>

              <div className="field-pair">
                <label className="field" htmlFor="origin">
                  <span>Origin</span>
                  <input
                    id="origin"
                    name="origin"
                    type="text"
                    value={form.origin}
                    onChange={(e) => updateField("origin", e.target.value)}
                    aria-invalid={Boolean(fieldErrors.origin) || undefined}
                    aria-describedby={fieldErrors.origin ? "origin-error" : undefined}
                  />
                  {fieldErrors.origin && (
                    <span className="field-error" id="origin-error">{fieldErrors.origin}</span>
                  )}
                </label>
                <label className="field" htmlFor="destination">
                  <span>Destination</span>
                  <input
                    id="destination"
                    name="destination"
                    type="text"
                    value={form.destination}
                    onChange={(e) => updateField("destination", e.target.value)}
                    aria-invalid={Boolean(fieldErrors.destination) || undefined}
                    aria-describedby={fieldErrors.destination ? "destination-error" : undefined}
                  />
                  {fieldErrors.destination && (
                    <span className="field-error" id="destination-error">{fieldErrors.destination}</span>
                  )}
                </label>
              </div>

              <div className="field-pair">
                <label className="field" htmlFor="outbound_price">
                  <span>Outbound price (USD)</span>
                  <input
                    id="outbound_price"
                    name="outbound_price"
                    type="text"
                    inputMode="decimal"
                    className="mono"
                    value={form.outbound_price}
                    onChange={(e) => updateField("outbound_price", e.target.value)}
                    aria-invalid={Boolean(fieldErrors.outbound_price) || undefined}
                    aria-describedby={fieldErrors.outbound_price ? "outbound_price-error" : undefined}
                  />
                  {fieldErrors.outbound_price && (
                    <span className="field-error" id="outbound_price-error">{fieldErrors.outbound_price}</span>
                  )}
                </label>
                <label className="field" htmlFor="weekly_frequency">
                  <span>Weekly frequency</span>
                  <input
                    id="weekly_frequency"
                    name="weekly_frequency"
                    type="number"
                    min="1"
                    max="14"
                    className="mono"
                    value={form.weekly_frequency}
                    onChange={(e) => updateField("weekly_frequency", e.target.value)}
                    aria-invalid={Boolean(fieldErrors.weekly_frequency) || undefined}
                    aria-describedby={fieldErrors.weekly_frequency ? "weekly_frequency-error" : undefined}
                  />
                  {fieldErrors.weekly_frequency && (
                    <span className="field-error" id="weekly_frequency-error">{fieldErrors.weekly_frequency}</span>
                  )}
                </label>
              </div>

              <label className="field" htmlFor="delivery_window">
                <span>Delivery window</span>
                <input
                  id="delivery_window"
                  name="delivery_window"
                  type="text"
                  className="mono"
                  value={form.delivery_window}
                  onChange={(e) => updateField("delivery_window", e.target.value)}
                  aria-invalid={Boolean(fieldErrors.delivery_window) || undefined}
                  aria-describedby={fieldErrors.delivery_window ? "delivery_window-error" : undefined}
                />
                {fieldErrors.delivery_window && (
                  <span className="field-error" id="delivery_window-error">{fieldErrors.delivery_window}</span>
                )}
              </label>

              <label className="field" htmlFor="margin_floor">
                <span>Margin floor (fraction, e.g. 0.15)</span>
                <input
                  id="margin_floor"
                  name="margin_floor"
                  type="text"
                  inputMode="decimal"
                  className="mono"
                  value={form.margin_floor}
                  onChange={(e) => updateField("margin_floor", e.target.value)}
                  aria-invalid={Boolean(fieldErrors.margin_floor) || undefined}
                  aria-describedby={fieldErrors.margin_floor ? "margin_floor-error" : undefined}
                />
                {fieldErrors.margin_floor && (
                  <span className="field-error" id="margin_floor-error">{fieldErrors.margin_floor}</span>
                )}
              </label>

              <div className="form-actions">
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={pending}
                >
                  {pending ? "Evaluating…" : "Evaluate quote"}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleResetDemo}
                >
                  Reset demo
                </button>
              </div>

              {!latestMatchesForm && currentResult && (
                <p className="dirty-note" role="status">
                  Inputs changed since the last evaluation. Approval is cleared until re-evaluated.
                </p>
              )}
            </form>
          )}
        </aside>

        <div className="results-column">
          {loadError && (
            <div className="banner banner-error" role="alert">
              <strong>Unable to load demo request</strong>
              <p>{loadError}</p>
            </div>
          )}

          {errorBanner && (
            <div
              ref={errorBannerRef}
              tabIndex={-1}
              className={`banner ${errorBanner.kind === "review" ? "banner-review" : "banner-error"}`}
              role="alert"
            >
              <strong>{errorBanner.title}</strong>
              <ul>
                {errorBanner.details.map((line) => (
                  <li key={`${errorBanner.kind}-${line}`}>{line}</li>
                ))}
              </ul>
            </div>
          )}

          {pending && (
            <div className="banner banner-pending">
              {baselineResult || currentResult
                ? "Evaluating route costs and fleet availability… Previous completed results remain visible below."
                : "Evaluating route costs and fleet availability…"}
            </div>
          )}

          <MarginScale baseline={baselineResult} current={currentResult} />

          {previousRepriceRef && (
            <div className="reference-strip" aria-label="Previous reprice scenario reference">
              <span>Previous scenario reference</span>
              <span className="mono">
                {formatUsd(previousRepriceRef.price)} · {formatDisplayPercent(previousRepriceRef.margin_percent_display)} · {previousRepriceRef.recommendation}
              </span>
            </div>
          )}

          {showCostDelta && (
            <div className="cost-delta-strip" aria-label="Route cost change from baseline">
              <span className="cost-delta-item mono">
                Return-load credit: {formatUsd(baselinePricing.return_load_credit)} → {formatUsd(currentPricing.return_load_credit)}
              </span>
              <span className="cost-delta-sep" aria-hidden="true">·</span>
              <span className="cost-delta-item mono">
                Net route cost: {formatUsd(baselinePricing.net_route_cost)} → {formatUsd(currentPricing.net_route_cost)}
              </span>
            </div>
          )}

          <div className="comparison-grid">
            <QuoteCard
              title="Baseline quote"
              subtitle="First confirmed return-load evaluation"
              result={baselineResult}
              muted={Boolean(currentResult && currentResult !== baselineResult)}
            />
            <QuoteCard
              title="Current scenario"
              subtitle={
                currentResult
                  ? pending
                    ? "Refreshing with latest inputs…"
                    : latestMatchesForm
                      ? "Matches current inputs"
                      : "Out of date — evaluate again"
                  : "Awaiting evaluation"
              }
              result={currentResult}
              stale={Boolean(currentResult && !latestMatchesForm)}
              busy={Boolean(currentResult && pending)}
            />
          </div>

          <section className="action-bar" aria-label="Pricing decision actions">
            <div className="action-bar-group">
              {canApplyMinimum && (
                <button
                  type="button"
                  className="btn btn-accent"
                  onClick={handleApplyMinimum}
                >
                  Apply {formatUsd(currentResult.minimum_price, { whole: true })} minimum
                </button>
              )}
              <button
                type="button"
                className={`btn btn-approve ${localDecision === "approved" ? "btn-selected-approve" : ""}`.trim()}
                disabled={!canApprove}
                aria-pressed={localDecision === "approved"}
                onClick={() => {
                  setLocalDecision("approved");
                  announceStatus("Approved locally");
                }}
              >
                {localDecision === "approved" ? "Approved locally" : "Approve locally"}
              </button>
              <button
                type="button"
                className={`btn btn-secondary ${localDecision === "declined" ? "btn-selected-decline" : ""}`.trim()}
                disabled={!canDecline}
                aria-pressed={localDecision === "declined"}
                onClick={() => {
                  if (!canDecline) return;
                  setLocalDecision("declined");
                  announceStatus("Declined locally");
                }}
              >
                {localDecision === "declined" ? "Declined locally" : "Decline"}
              </button>
            </div>
            <p
              className={`action-disclaimer ${localDecision === "approved" ? "action-feedback-approved" : localDecision === "declined" ? "action-feedback-declined" : ""}`.trim()}
            >
              {approveHelperText}
            </p>
          </section>

          {activeHeadlineResult && (() => {
            const fleetEvidence = activeHeadlineResult.supporting_evidence?.fleet;
            const validationIssues = activeHeadlineResult.supporting_evidence?.validation_issues || [];
            const verifiedInfeasibleDecline =
              activeHeadlineResult.status === "ok" &&
              activeHeadlineResult.recommendation === "Decline" &&
              activeHeadlineResult.feasibility === false &&
              fleetEvidence?.available === false;
            const verifiedNeedsReview =
              activeHeadlineResult.status === "needs_review" &&
              validationIssues.length > 0;
            const infeasibleReasonText =
              Number(fleetEvidence?.available_trucks) === 0
                ? "No trucks are available for the requested delivery window."
                : "Fleet capacity is unavailable for the requested delivery window.";

            return (
            <details className="why-panel">
              <summary>
                <span className="why-summary-content">
                  <span className="why-summary-title">Why this quote?</span>
                  <span className="why-summary-hint">
                    Summary note, fleet and cost details, and evaluation log
                  </span>
                </span>
              </summary>
              <div className="why-body">
                {verifiedInfeasibleDecline ? (
                  <div className="why-section">
                    <h3>Verified reason (from fleet availability)</h3>
                    <p>{infeasibleReasonText}</p>
                  </div>
                ) : verifiedNeedsReview ? (
                  <div className="why-section">
                    <h3>Why this needs review</h3>
                    <p>
                      Required verification records could not be confirmed ({validationIssues.length}{" "}
                      {validationIssues.length === 1 ? "issue" : "issues"}). Approval remains locked
                      until valid fleet and route-cost records are returned.
                    </p>
                  </div>
                ) : (
                  <div className="why-section">
                    <h3>Summary note</h3>
                    <p>
                      {activeHeadlineResult.agent_explanation ||
                        "No explanation was returned for this evaluation."}
                    </p>
                  </div>
                )}

                {activeHeadlineResult.supporting_evidence?.fleet && (
                  <div className="why-section">
                    <h3>Fleet availability</h3>
                    <p className="mono">
                      {activeHeadlineResult.supporting_evidence.fleet.available
                        ? `Available (${activeHeadlineResult.supporting_evidence.fleet.available_trucks} trucks)`
                        : "Unavailable (0 trucks)"}{" "}
                      · {activeHeadlineResult.supporting_evidence.fleet.delivery_window}
                    </p>
                    <p className="muted-copy">
                      {activeHeadlineResult.supporting_evidence.fleet.notes}
                    </p>
                  </div>
                )}

                {activeHeadlineResult.supporting_evidence?.route_costs && (
                  <div className="why-section">
                    <h3>Route cost details</h3>
                    <p className="mono">
                      Round-trip cost:{" "}
                      {formatUsd(activeHeadlineResult.supporting_evidence.route_costs.round_trip_cost)}{" "}
                      · Confirmed return load:{" "}
                      {formatUsd(activeHeadlineResult.supporting_evidence.route_costs.confirmed_return_load_revenue)}
                    </p>
                  </div>
                )}

                {activeHeadlineResult.supporting_evidence?.tool_calls?.length > 0 && (
                  <div className="why-section">
                    <div className="why-section-head">
                      <h3>Evaluation log</h3>
                      {Number.isFinite(Number(activeHeadlineResult.elapsed_ms)) && (
                        <span className="why-elapsed mono">
                          Total {(activeHeadlineResult.elapsed_ms / 1000).toFixed(2)}s
                        </span>
                      )}
                    </div>
                    <div className="table-scroll">
                      <table className="evidence-table">
                        <thead>
                          <tr>
                            <th>Tool</th>
                            <th>Outcome</th>
                            <th className="num">Elapsed</th>
                            <th>Key arguments</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeHeadlineResult.supporting_evidence.tool_calls.map((call) => {
                            const argsJson = JSON.stringify(call.arguments);
                            return (
                              <tr key={`${call.tool_name}-${call.outcome}-${argsJson}`}>
                                <td className="mono" data-label="Tool">{call.tool_name}</td>
                                <td data-label="Outcome">{call.outcome}</td>
                                <td className="mono num" data-label="Elapsed">
                                  {call.elapsed_ms.toFixed(1)} ms
                                </td>
                                <td className="mono args-cell" data-label="Key arguments">
                                  {argsJson}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            </details>
            );
          })()}
        </div>
      </main>
    </div>
  );
}
