import { useState } from "react";
import type { FormEvent } from "react";
import type { RunSnapshot } from "./generated/RunSnapshot";

export function PendingDecision({
  run,
  send,
}: {
  run: RunSnapshot;
  send: (action: "answer" | "approve", value: unknown) => Promise<void>;
}) {
  const [customer, setCustomer] = useState("");
  const [hours, setHours] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const pending = run.pending ?? {};
  const fields = Array.isArray(pending.fields) ? pending.fields : [];
  const message =
    typeof pending.message === "string"
      ? pending.message
      : "Your decision is needed.";
  async function respond(action: "answer" | "approve", value: unknown) {
    setSubmitted(true);
    setError("");
    try {
      await send(action, value);
    } catch (e) {
      setSubmitted(false);
      setError(e instanceof Error ? e.message : "Please try again.");
    }
  }
  function answer(event: FormEvent) {
    event.preventDefault();
    void respond("answer", {
      ...(fields.includes("target_customer")
        ? { target_customer: customer }
        : {}),
      ...(fields.includes("estimated_hours")
        ? { estimated_hours: Number(hours) }
        : {}),
    });
  }
  if (
    run.status !== "WAITING_APPROVAL" &&
    run.status !== "WAITING_CLARIFICATION"
  )
    return null;
  return (
    <section className="card" aria-label="Run decision">
      <h2>
        {run.status === "WAITING_APPROVAL"
          ? "Continue the additional analysis?"
          : "A little more detail"}
      </h2>
      <p>{message}</p>
      {error && <p role="alert">{error}</p>}
      {run.status === "WAITING_APPROVAL" ? (
        <div className="form-footer">
          <button
            type="button"
            disabled={submitted}
            onClick={() => void respond("approve", { approved: false })}
          >
            Decline
          </button>
          <button
            className="primary"
            type="button"
            disabled={submitted}
            onClick={() => void respond("approve", { approved: true })}
          >
            Approve analysis
          </button>
        </div>
      ) : (
        <form onSubmit={answer}>
          {fields.includes("target_customer") && (
            <label>
              Target customer
              <input
                required
                minLength={2}
                maxLength={400}
                value={customer}
                onChange={(e) => setCustomer(e.target.value)}
              />
            </label>
          )}
          {fields.includes("estimated_hours") && (
            <label>
              Estimated total build effort (person-hours)
              <input
                required
                type="number"
                min={0}
                step="any"
                value={hours}
                onChange={(e) => setHours(e.target.value)}
              />
              <small>Total effort across the team, not hours per week.</small>
            </label>
          )}
          <button className="primary" disabled={submitted}>
            Continue validation
          </button>
        </form>
      )}
      {submitted && (
        <p role="status">Decision sent. Waiting for the run to continue…</p>
      )}
    </section>
  );
}
