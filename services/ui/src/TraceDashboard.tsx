import { useState } from "react";
import { api } from "./api";

type Metrics = {
  records: number;
  runs: number;
  calls: number;
  cost_measurements: number;
  observed_cost_usd: number | null;
  cache_lookups: number;
  cache_hit_rate: number | null;
  truncated: boolean;
  fallbacks_used?: number | null;
  fallback_unavailable?: number | null;
  approval_requests?: number | null;
  approvals?: number | null;
  declines?: number | null;
  blocked_injections?: number | null;
  agents: Record<
    string,
    {
      observed_calls: number;
      latency_measurements: number;
      p95_latency_ms: number | null;
    }
  >;
};

function count(value: number | null | undefined) {
  return typeof value === "number" && Number.isInteger(value) && value >= 0
    ? String(value)
    : "unmeasured";
}

export function TraceDashboard() {
  const [value, setValue] = useState<Metrics | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh() {
    setBusy(true);
    setError("");
    setValue(null);
    try {
      setValue(await api<Metrics>("/metrics"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Metrics unavailable");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card" aria-label="Workflow observations">
      <h2>Workflow observations</h2>
      <button disabled={busy} onClick={() => void refresh()}>
        {busy ? "Loading..." : "Load my metrics"}
      </button>
      {error && <p role="alert">{error}</p>}
      {value && (
        <>
          {value.truncated && (
            <p>Showing the first 10,000 stored observations.</p>
          )}
          <p>
            {value.runs} runs; {value.records} observations; {value.calls}{" "}
            recorded tool/model calls
          </p>
          <p>
            Cache hit rate{" "}
            {value.cache_hit_rate === null
              ? "unmeasured"
              : (100 * value.cache_hit_rate).toFixed(1) + "%"}{" "}
            across {value.cache_lookups} lookups.
          </p>
          <p>
            Observed cost{" "}
            {value.observed_cost_usd === null
              ? "unmeasured"
              : "$" + value.observed_cost_usd.toFixed(4)}{" "}
            across {value.cost_measurements} measured calls.
          </p>
          <dl aria-label="Recorded workflow decisions">
            <dt>Fallbacks used</dt>
            <dd>{count(value.fallbacks_used)}</dd>
            <dt>Fallbacks unavailable</dt>
            <dd>{count(value.fallback_unavailable)}</dd>
            <dt>Approval requests</dt>
            <dd>{count(value.approval_requests)}</dd>
            <dt>Approvals recorded</dt>
            <dd>{count(value.approvals)}</dd>
            <dt>Declines recorded</dt>
            <dd>{count(value.declines)}</dd>
            <dt>Blocked instructions</dt>
            <dd>{count(value.blocked_injections)}</dd>
          </dl>
          <p>
            Counts reflect stored observations for your account. Missing records
            are not proof that an event never happened.
          </p>
          {Object.entries(value.agents).map(([name, agent]) => (
            <p key={name}>
              {name}; {agent.observed_calls} calls; p95{" "}
              {agent.p95_latency_ms === null
                ? "unmeasured"
                : agent.p95_latency_ms.toFixed(0) + " ms"}{" "}
              ; {agent.latency_measurements} latency measurements
            </p>
          ))}
        </>
      )}
    </section>
  );
}
