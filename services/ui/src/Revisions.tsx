import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type { RunSnapshot } from "./generated/RunSnapshot";
import type { Verdict } from "./generated/Verdict";
import type { ScoredEvaluation } from "./generated/ScoredEvaluation";
import type { WhatIfInput } from "./generated/WhatIfInput";
import type { StartRunReply } from "./generated/StartRunReply";

export const dimensionNames: Record<string, string> = {
  demand_pain: "Demand & pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility",
  risk: "Risk",
  learning: "Learning & portfolio",
};
export type SavedVersion = {
  version: number;
  run_id?: string;
  verdict: Verdict | null;
  input: RunSnapshot["input"];
};

export function RevisionActions({
  verdict,
  started,
}: {
  verdict: Verdict;
  started: (runId: string) => Promise<void>;
}) {
  const [idea, setIdea] = useState<WhatIfInput["idea"] | null>(null);
  const [snapshot, setSnapshot] = useState<ScoredEvaluation | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dimension, setDimension] = useState("demand_pain");
  const [objection, setObjection] = useState("");
  const [citations, setCitations] = useState<string[]>([]);
  const retry = useRef({ signature: "", key: "" });
  useEffect(() => {
    let active = true;
    setIdea(null);
    setSnapshot(null);
    setError("");
    void api<ScoredEvaluation>(`/runs/${verdict.run_id}/evaluation`)
      .then((value) => {
        if (!active) return;
        setSnapshot(value);
        setIdea(value.idea);
      })
      .catch(async () => {
        try {
          const old = await api<RunSnapshot>(`/runs/${verdict.run_id}`);
          if (active) setIdea(old.input.idea);
        } catch (e) {
          if (active)
            setError(
              e instanceof Error ? e.message : "Could not load this version.",
            );
        }
      });
    return () => {
      active = false;
    };
  }, [verdict.run_id]);
  async function submit(action: "whatif" | "challenge", body: unknown) {
    setBusy(true);
    setError("");
    const signature = JSON.stringify({ action, body });
    if (retry.current.signature !== signature)
      retry.current = { signature, key: crypto.randomUUID() };
    try {
      const reply = await api<StartRunReply>(
        `/ideas/${verdict.idea_id}/${action}`,
        "POST",
        body,
        { "Idempotency-Key": retry.current.key },
      );
      await started(reply.run_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }
  function apply(event: FormEvent) {
    event.preventDefault();
    if (idea) void submit("whatif", { base_run_id: verdict.run_id, idea });
  }
  function challenge(event: FormEvent) {
    event.preventDefault();
    void submit("challenge", {
      base_run_id: verdict.run_id,
      dimension,
      objection,
      evidence_ids: citations,
    });
  }
  return (
    <section className="card" aria-label="Version actions">
      <h2>Explore a change. Keep the original.</h2>
      <p>
        Targets above are hypothetical. Apply a concrete change and run a new
        evaluation with your current saved profile.
      </p>
      {error && <p role="alert">{error}</p>}
      {snapshot?.challenge && (
        <div className="notice">
          <b>Challenge {snapshot.challenge.status.replaceAll("_", " ")}</b>
          <p>{snapshot.challenge.reason}</p>
        </div>
      )}
      {idea ? (
        <form onSubmit={apply}>
          <label>
            Revised name
            <input
              required
              minLength={3}
              maxLength={240}
              value={idea.title}
              onChange={(e) => setIdea({ ...idea, title: e.target.value })}
            />
          </label>
          <label>
            Concrete scope or approach change
            <textarea
              required
              minLength={10}
              maxLength={12000}
              rows={3}
              value={idea.text}
              onChange={(e) => setIdea({ ...idea, text: e.target.value })}
            />
          </label>
          <div className="form-grid">
            <label>
              Revised target customer
              <input
                maxLength={400}
                minLength={2}
                value={idea.target_customer ?? ""}
                onChange={(e) =>
                  setIdea({ ...idea, target_customer: e.target.value || null })
                }
              />
            </label>
            <label>
              Revised person-hours
              <input
                type="number"
                min={0}
                step="any"
                value={idea.estimated_hours ?? ""}
                onChange={(e) =>
                  setIdea({
                    ...idea,
                    estimated_hours:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              />
            </label>
          </div>
          <button className="primary" disabled={busy}>
            Evaluate as a new version ↗
          </button>
        </form>
      ) : (
        <p>Loading saved inputs…</p>
      )}
      <details>
        <summary>Challenge a scored claim</summary>
        <p>
          Cite the saved evidence supporting your objection. Unsupported or
          unverified objections do not lower scores.
        </p>
        {!snapshot ? (
          <p>
            This older version has no saved scoring inputs. Revalidate it before
            making a challenge.
          </p>
        ) : (
          <form onSubmit={challenge}>
            <label>
              Claim dimension
              <select
                value={dimension}
                onChange={(e) => setDimension(e.target.value)}
              >
                {Object.entries(dimensionNames).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <p>
              {verdict.scores.find((s) => s.dimension === dimension)?.reason}
            </p>
            <label>
              Your evidence-backed objection
              <textarea
                required
                minLength={10}
                maxLength={2000}
                rows={3}
                value={objection}
                onChange={(e) => setObjection(e.target.value)}
              />
            </label>
            <fieldset>
              <legend>Supporting saved sources (up to eight)</legend>
              {(verdict.evidence ?? []).map((e) => (
                <label key={e.evidence_id}>
                  <input
                    type="checkbox"
                    checked={citations.includes(e.evidence_id)}
                    onChange={(event) =>
                      setCitations(
                        event.target.checked
                          ? [...citations, e.evidence_id].slice(0, 8)
                          : citations.filter((id) => id !== e.evidence_id),
                      )
                    }
                  />
                  {e.source}: {e.quote.slice(0, 180)}{" "}
                  <a href={e.url} target="_blank" rel="noreferrer">
                    Read source ↗
                  </a>
                </label>
              ))}
            </fieldset>
            <button
              className="primary"
              disabled={busy || citations.length === 0}
            >
              Ask the critic ↗
            </button>
          </form>
        )}
      </details>
    </section>
  );
}

export function CompareIdeas({
  ideas,
}: {
  ideas: { id: string; title: string }[];
}) {
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");
  const [leftVersions, setLeftVersions] = useState<SavedVersion[]>([]);
  const [rightVersions, setRightVersions] = useState<SavedVersion[]>([]);
  const [leftRun, setLeftRun] = useState("");
  const [rightRun, setRightRun] = useState("");
  const [result, setResult] = useState<{
    left: RunSnapshot;
    right: RunSnapshot;
  } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setLeftRun("");
    setLeftVersions([]);
    setResult(null);
    if (left)
      void api<SavedVersion[]>(`/ideas/${left}/versions`)
        .then((v) => {
          if (active) setLeftVersions(v.filter((x) => x.verdict && x.run_id));
        })
        .catch((e) => {
          if (active) setError(String(e));
        });
    return () => {
      active = false;
    };
  }, [left]);
  useEffect(() => {
    let active = true;
    setRightRun("");
    setRightVersions([]);
    setResult(null);
    if (right)
      void api<SavedVersion[]>(`/ideas/${right}/versions`)
        .then((v) => {
          if (active) setRightVersions(v.filter((x) => x.verdict && x.run_id));
        })
        .catch((e) => {
          if (active) setError(String(e));
        });
    return () => {
      active = false;
    };
  }, [right]);
  async function compare(event: FormEvent) {
    event.preventDefault();
    setError("");
    setResult(null);
    try {
      setResult(
        await api(
          `/compare?left=${encodeURIComponent(leftRun)}&right=${encodeURIComponent(rightRun)}`,
        ),
      );
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Could not compare these versions.",
      );
    }
  }
  function options(versions: SavedVersion[]) {
    return (
      <>
        <option value="">Choose a completed version</option>
        {versions.map((v) => (
          <option key={v.run_id} value={v.run_id}>
            Version {v.version} · {v.verdict?.verdict}
          </option>
        ))}
      </>
    );
  }
  return (
    <section className="card" aria-label="Compare ideas">
      <h2>Compare two saved versions</h2>
      <p>
        Each column keeps its own saved profile, weights and evidence. Missing
        scores are not zero.
      </p>
      <form onSubmit={compare}>
        <div className="form-grid">
          <div>
            <label>
              First idea
              <select value={left} onChange={(e) => setLeft(e.target.value)}>
                <option value="">Choose an idea</option>
                {ideas.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              First version
              <select
                value={leftRun}
                onChange={(e) => {
                  setLeftRun(e.target.value);
                  setResult(null);
                }}
              >
                {options(leftVersions)}
              </select>
            </label>
          </div>
          <div>
            <label>
              Second idea
              <select value={right} onChange={(e) => setRight(e.target.value)}>
                <option value="">Choose an idea</option>
                {ideas.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Second version
              <select
                value={rightRun}
                onChange={(e) => {
                  setRightRun(e.target.value);
                  setResult(null);
                }}
              >
                {options(rightVersions)}
              </select>
            </label>
          </div>
        </div>
        <button className="primary" disabled={!leftRun || !rightRun}>
          Compare six dimensions
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div style={{ overflowX: "auto" }}>
          <table>
            <caption>Saved scoring comparison</caption>
            <thead>
              <tr>
                <th>Dimension</th>
                {[result.left, result.right].map((run, i) => (
                  <th key={i}>
                    {run.input.idea.title} · v{run.version}
                    <br />
                    {run.result?.verdict} · profile {run.input.profile.version}{" "}
                    ({run.input.profile.goal})
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(dimensionNames).map(([dimension, name]) => (
                <tr key={dimension}>
                  <th scope="row">{name}</th>
                  {[result.left, result.right].map((run, i) => {
                    const score = run.result?.scores.find(
                      (s) => s.dimension === dimension,
                    );
                    return (
                      <td key={i}>
                        {score?.score == null
                          ? "Abstained"
                          : `${score.score.toFixed(1)} / 5`}
                        <br />
                        {score
                          ? `${Math.round(score.confidence * 100)}% confidence`
                          : "No score"}
                        {run.result &&
                          ` · ${run.result.weights[dimension as keyof typeof run.result.weights]}% weight`}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
