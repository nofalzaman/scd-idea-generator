import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { api } from "./api";
import type { DiscoveryResult } from "./generated/DiscoveryResult";
import type { RunSnapshot } from "./generated/RunSnapshot";
import type { Verdict } from "./generated/Verdict";

export function DiscoverIntake({
  disabled,
  submit,
}: {
  disabled: boolean;
  submit: (topic: string) => Promise<void>;
}) {
  const [topic, setTopic] = useState("");
  function start(event: FormEvent) {
    event.preventDefault();
    void submit(topic.trim() || "General student project ideas");
  }
  return (
    <form className="card idea-form" onSubmit={start}>
      <span className="eyebrow">EXPLORE A DIRECTION</span>
      <h2>Find an idea that fits your profile.</h2>
      <p>
        Explore a niche or leave it blank for general ideas. Proposed ideas are
        hypotheses; each needs its own evidence and validation before a verdict.
      </p>
      <label>
        Niche or topic <span className="optional">optional</span>
        <input
          minLength={3}
          maxLength={240}
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="e.g. developer workflow tools"
        />
      </label>
      <button className="primary" disabled={disabled}>
        Discover ideas ↗
      </button>
    </form>
  );
}

export function DiscoveryResults({
  value,
  renderVerdict,
}: {
  value: DiscoveryResult;
  renderVerdict: (verdict: Verdict) => ReactNode;
}) {
  const [children, setChildren] = useState<Record<string, RunSnapshot>>({});
  const [failed, setFailed] = useState<string[]>([]);
  const key = value.candidates.map((c) => c.validation_run_id).join(",");
  useEffect(() => {
    let active = true;
    setChildren({});
    setFailed([]);
    const ids = key ? key.split(",") : [];
    void Promise.allSettled(
      ids.map((id) => api<RunSnapshot>(`/runs/${id}`)),
    ).then((results) => {
      if (!active) return;
      const loaded: Record<string, RunSnapshot> = {};
      const errors: string[] = [];
      results.forEach((result, index) => {
        if (result.status === "fulfilled") loaded[ids[index]] = result.value;
        else errors.push(ids[index]);
      });
      setChildren(loaded);
      setFailed(errors);
    });
    return () => {
      active = false;
    };
  }, [key]);
  return (
    <section aria-label="Discovery results">
      <div className="card">
        <span className="eyebrow">YOUR SHORTLIST</span>
        <h2>Evidence first. A verdict for each idea.</h2>
        <p>
          Ranked by completed validation score, with missing scores last. These
          are project hypotheses, not proof of customer demand.
        </p>
        {(value.missing ?? []).length > 0 && (
          <div className="missing">
            <h3>What evidence is missing?</h3>
            <ul>
              {(value.missing ?? []).map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          </div>
        )}
        {value.candidates.length === 0 && (
          <p>
            No verified ideas survived this search. Narrow the topic or collect
            more independent evidence before trying again.
          </p>
        )}
      </div>
      {value.candidates.map((candidate, index) => {
        const child = children[candidate.validation_run_id];
        return (
          <article className="card" key={candidate.validation_run_id}>
            <span className="eyebrow">HYPOTHESIS {index + 1}</span>
            <h2>{candidate.idea.title}</h2>
            <p>{candidate.idea.text}</p>
            <p>{candidate.rationale}</p>
            <details>
              <summary>Why this idea was proposed</summary>
              {candidate.gap_evidence_ids.map((id) => {
                const source = value.evidence.find((e) => e.evidence_id === id);
                return source ? (
                  <blockquote key={id}>
                    <p>{source.quote}</p>
                    <a href={source.url} target="_blank" rel="noreferrer">
                      {source.source} · {id}
                    </a>
                  </blockquote>
                ) : null;
              })}
            </details>
            {child?.result ? (
              renderVerdict(child.result)
            ) : (
              <p role="status">
                {child
                  ? `Validation ended ${child.status.replaceAll("_", " ")}. No verdict was produced.`
                  : failed.includes(candidate.validation_run_id)
                    ? "Could not load this validation. Reopen the search from history to retry."
                    : "Loading the saved validation…"}
              </p>
            )}
          </article>
        );
      })}
      {(value.dropped?.length ?? 0) > 0 && (
        <section className="card">
          <h3>Ideas ruled out by evidence</h3>
          {value.dropped?.map((item, i) => (
            <div key={i}>
              <h4>{item.title}</h4>
              <p>{item.reason}</p>
              <p>{item.evidence_ids.join(", ")}</p>
            </div>
          ))}
        </section>
      )}
    </section>
  );
}
