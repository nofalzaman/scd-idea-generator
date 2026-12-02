import { TraceDashboard } from "./TraceDashboard";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, apiBase } from "./api";
import { CompareIdeas, RevisionActions } from "./Revisions";
import type { SavedVersion } from "./Revisions";
import { DiscoverIntake, DiscoveryResults } from "./Discover";
import { PendingDecision } from "./PendingDecision";
import type { Profile } from "./generated/Profile";
import type { ProfileInput } from "./generated/ProfileInput";
import type { Verdict } from "./generated/Verdict";
import type { RunEvent } from "./generated/RunEvent";
import type { RunSnapshot } from "./generated/RunSnapshot";
import type { StartRunReply } from "./generated/StartRunReply";

const defaults: ProfileInput = {
  skills: ["python", "react"],
  hours_per_week: 10,
  weeks_available: 12,
  team_size: 2,
  compute: "laptop",
  goal: "portfolio",
  interests: ["developer tools"],
};
const names: Record<string, string> = {
  demand_pain: "Demand & pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility",
  risk: "Risk",
  learning: "Learning & portfolio",
};
const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : "Please try again.";
const decision = (value: string) => value.replaceAll("_", " ");
type User = { id: string; email: string };
type Idea = { id: string; title: string; source: string };

function Mark() {
  return (
    <span className="mark" aria-hidden="true">
      <svg viewBox="0 0 32 32">
        <path d="M16 3 28 10v13L16 30 4 23V10Z" />
        <path d="m4 10 12 7 12-7M16 17v13M10 7l12 7v9" />
      </svg>
    </span>
  );
}

export function VerdictCard({ value }: { value: Verdict }) {
  const flips = value.sensitivity.filter(
    (item) => item.verdict !== value.verdict,
  );
  return (
    <section className="card verdict-card" aria-label="Verdict card">
      <div className="section-top">
        <div>
          <span className="eyebrow">THE DECISION</span>
          <h2>Your idea, under the lens.</h2>
        </div>
        <span className="version">Version {value.version}</span>
      </div>
      {value.synthetic && (
        <div className="demo-note">
          Demonstration result · These sources and scores are synthetic.
        </div>
      )}
      <div className="decision-line">
        <span
          className={`decision ${value.verdict.toLowerCase().replaceAll("_", "-")}`}
        >
          {decision(value.verdict)}
        </span>
        <span className={`stability ${value.stability.toLowerCase()}`}>
          {value.stability.toLowerCase()}
        </span>
      </div>
      <p className="reason">{value.explanation}</p>
      <div className="summary-numbers">
        <div>
          <strong>
            {value.score == null ? "—" : value.score.toFixed(1)}
            <small>/100</small>
          </strong>
          <span>Weighted score</span>
        </div>
        <div>
          <strong>
            {Math.round(value.confidence * 100)}
            <small>%</small>
          </strong>
          <span>Evidence confidence</span>
        </div>
        <div>
          <strong>
            {flips.length}
            <small>/ {value.sensitivity.length}</small>
          </strong>
          <span>Checks that flip</span>
        </div>
      </div>
      {value.missing.length > 0 && (
        <div className="missing">
          <h3>What evidence is missing?</h3>
          <ul>
            {value.missing.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="gates">
        {Object.entries(value.gates).map(([name, gate]) => (
          <div key={name} className={`gate ${gate.status}`}>
            <span aria-hidden="true">
              {gate.status === "pass"
                ? "✓"
                : gate.status === "fail"
                  ? "×"
                  : "–"}
            </span>
            <div>
              <b>{name}</b>
              <p>{gate.reason}</p>
            </div>
          </div>
        ))}
      </div>
      <h3 className="subheading">Six dimensions. One clear picture.</h3>
      <div className="dimensions">
        {value.scores.map((score) => (
          <div className="dimension" key={score.dimension}>
            <div>
              <b>{names[score.dimension]}</b>
              <span>
                {score.score == null
                  ? "Abstained"
                  : `${score.score.toFixed(1)} / 5`}
              </span>
            </div>
            <div className="bar">
              <i style={{ width: `${(score.score ?? 0) * 20}%` }} />
            </div>
            <p>{score.reason}</p>
            <small>
              {value.weights[score.dimension]}% weight ·{" "}
              {Math.round(score.confidence * 100)}% confidence
            </small>
            <div className="citations">
              {score.evidence_ids.map((id) => {
                const source = value.evidence?.find(
                  (item) => item.evidence_id === id,
                );
                return source ? (
                  <a
                    key={id}
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {source.source} ↗
                  </a>
                ) : (
                  <span key={id}>{id}</span>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      {flips.length > 0 && (
        <details>
          <summary>See what changes the verdict</summary>
          <ul>
            {flips.map((item, i) => (
              <li key={i}>
                {names[item.parameter.split(".")[1]] ?? item.parameter}{" "}
                {item.parameter.startsWith("weight.") ? "weight" : "score"}{" "}
                {item.delta > 0 ? "+" : ""}
                {item.parameter.startsWith("weight.")
                  ? `${item.delta * 100}%`
                  : item.delta}
                : {decision(item.verdict)} ({item.score.toFixed(1)})
              </li>
            ))}
          </ul>
        </details>
      )}
      {value.what_would_make_go.length > 0 && (
        <div className="next-step">
          <span className="eyebrow">A PATH FORWARD</span>
          <h3>What could make this GO?</h3>
          {value.what_would_make_go.map((item, i) => (
            <div key={i}>
              <p>
                {String(item.change ?? "Gather new evidence and re-evaluate.")}
              </p>
              {item.dimension_targets != null && (
                <p className="target-list">
                  {Object.entries(
                    item.dimension_targets as Record<string, number>,
                  )
                    .map(
                      ([key, target]) =>
                        `${names[key] ?? key}: ${target.toFixed(2)} / 5`,
                    )
                    .join(" · ")}
                </p>
              )}
            </div>
          ))}
          <small>
            Targets are hypotheses. New evidence and a fresh evaluation are
            needed before the result changes.
          </small>
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);
  const [signUp, setSignUp] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<
    "profile" | "validate" | "discover" | "history"
  >("profile");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<ProfileInput>(defaults);
  const [skillText, setSkillText] = useState(defaults.skills.join(", "));
  const [interestText, setInterestText] = useState(
    defaults.interests.join(", "),
  );
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [customer, setCustomer] = useState("");
  const [effort, setEffort] = useState("");
  const [niche, setNiche] = useState("");
  const [mode, setMode] = useState("");
  const [discoverReady, setDiscoverReady] = useState(false);
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [history, setHistory] = useState<Idea[]>([]);
  const [versionChoices, setVersionChoices] = useState<SavedVersion[]>([]);
  const requestIdentity = useRef({ signature: "", key: "" });
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.id ?? null;

  useEffect(() => {
    let active = true;
    api<{ mode: string; discover?: boolean }>("/capabilities")
      .then((value) => {
        if (active) {
          setMode(value.mode);
          setDiscoverReady(value.discover === true);
        }
      })
      .catch(() => {});
    api<User>("/auth/me")
      .then((value) => {
        if (active) setUser(value);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setBooting(false);
      });
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    if (!user) {
      setProfile(null);
      setDraft(defaults);
      setSkillText(defaults.skills.join(", "));
      setInterestText(defaults.interests.join(", "));
      setTitle("");
      setText("");
      setCustomer("");
      setEffort("");
      setNiche("");
      setRun(null);
      setVerdict(null);
      setEvents([]);
      setHistory([]);
      setVersionChoices([]);
      setNotice("");
      requestIdentity.current = { signature: "", key: "" };
      return;
    }
    let active = true;
    api<Profile>("/profile")
      .then((value) => {
        if (!active) return;
        setProfile(value);
        const {
          skills,
          hours_per_week,
          weeks_available,
          team_size,
          compute,
          goal,
          interests,
        } = value;
        setDraft({
          skills,
          hours_per_week,
          weeks_available,
          team_size,
          compute,
          goal,
          interests,
        });
        setSkillText(skills.join(", "));
        setInterestText(interests.join(", "));
        setView("validate");
      })
      .catch(() => {
        if (active) setView("profile");
      });
    return () => {
      active = false;
    };
  }, [user]);
  useEffect(() => {
    let active = true;
    if (view === "history" && user)
      api<Idea[]>("/ideas")
        .then((value) => {
          if (active) setHistory(value);
        })
        .catch((e) => {
          if (active) setError(errorMessage(e));
        });
    return () => {
      active = false;
    };
  }, [view, user]);
  useEffect(() => {
    if (!run) return;
    const terminal = [
      "SUCCEEDED",
      "FAILED",
      "TIMED_OUT",
      "DECLINED",
      "CANCELLED",
    ].includes(run.status);
    const runId = run.run_id;
    let active = true;
    const source = new EventSource(`${apiBase()}/runs/${runId}/events`, {
      withCredentials: true,
    });
    const receive = (event: Event) => {
      if (!(event instanceof MessageEvent) || !event.data || !active) return;
      try {
        const record = JSON.parse(event.data) as RunEvent;
        setEvents((prior) =>
          prior.some((item) => item.sequence === record.sequence)
            ? prior
            : [...prior, record].sort((a, b) => a.sequence - b.sequence),
        );
      } catch {
        /* Reconnect/polling still recovers the authoritative result. */
      }
    };
    [
      "state",
      "agent",
      "tool",
      "spend",
      "clarification",
      "approval",
      "result",
      "error",
      "cache",
    ].forEach((kind) => source.addEventListener(kind, receive));
    const poll = async () => {
      try {
        const current = await api<RunSnapshot>(`/runs/${runId}`);
        if (!active) return;
        setRun(current);
        if (current.result) setVerdict(current.result);
        if (current.error) setError(current.error);
      } catch (e) {
        if (active) setError(errorMessage(e));
      }
    };
    source.addEventListener("close", () => source.close());
    if (!terminal) void poll();
    const timer = !terminal
      ? setInterval(() => {
          void poll();
        }, 1000)
      : null;
    return () => {
      active = false;
      if (timer) clearInterval(timer);
      source.close();
    };
  }, [run?.run_id, run?.status]);

  useEffect(() => {
    if (!run || run.status !== "SUCCEEDED" || !user) return;
    let active = true;
    void api<SavedVersion[]>(`/ideas/${run.idea_id}/versions`)
      .then((value) => {
        if (active) setVersionChoices(value);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [run?.run_id, run?.status, user?.id]);

  async function authenticate(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api<{ user: User }>(
        signUp ? "/auth/register" : "/auth/login",
        "POST",
        { email, password },
      );
      setPassword("");
      setUser(result.user);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const value = await api<Profile>("/profile", "PUT", {
        ...draft,
        skills: skillText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        interests: interestText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setProfile(value);
      setNotice(`Profile saved · version ${value.version ?? 1}`);
      setView("validate");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function validate(event: FormEvent) {
    event.preventDefault();
    const body = {
      title,
      text,
      niche: niche || "general",
      ...(customer.trim() ? { target_customer: customer.trim() } : {}),
      ...(effort !== "" ? { estimated_hours: Number(effort) } : {}),
    };
    await startRun("validate", body);
  }
  async function discover(topic: string) {
    await startRun("discover", {
      title: topic,
      text: `Find scoped student project hypotheses about ${topic}.`,
      niche: "general",
    });
  }
  async function startRun(kind: "validate" | "discover", body: unknown) {
    const owner = currentUser.current;
    setBusy(true);
    setError("");
    setNotice("");
    setVerdict(null);
    setRun(null);
    setEvents([]);
    setVersionChoices([]);
    const signature = JSON.stringify({ kind, body, profile });
    if (requestIdentity.current.signature !== signature)
      requestIdentity.current = { signature, key: crypto.randomUUID() };
    try {
      const started = await api<StartRunReply>(`/${kind}`, "POST", body, {
        "Idempotency-Key": requestIdentity.current.key,
      });
      if (currentUser.current !== owner) return;
      setMode(started.mode);
      const current = await api<RunSnapshot>(`/runs/${started.run_id}`);
      if (currentUser.current !== owner) return;
      setRun(current);
      if (current.result) setVerdict(current.result);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function openSavedRun(runId: string) {
    const owner = user?.id;
    if (currentUser.current !== owner) return;
    const saved = await api<RunSnapshot>(`/runs/${runId}`);
    if (currentUser.current !== owner) return;
    setRun(saved);
    setVerdict(saved.result);
    setEvents([]);
    setView(saved.input.kind === "discover" ? "discover" : "validate");
    setTitle(saved.input.idea.title);
    setText(saved.input.idea.text);
    setCustomer(saved.input.idea.target_customer ?? "");
    setEffort(
      saved.input.idea.estimated_hours == null
        ? ""
        : String(saved.input.idea.estimated_hours),
    );
    try {
      const choices = await api<SavedVersion[]>(
        `/ideas/${saved.idea_id}/versions`,
      );
      if (currentUser.current === owner) setVersionChoices(choices);
    } catch {
      /* The saved run still remains available. */
    }
  }
  function savedVerdict(value: Verdict) {
    return (
      <>
        <VerdictCard value={value} />
        <RevisionActions
          key={value.run_id}
          verdict={value}
          started={openSavedRun}
        />
      </>
    );
  }
  async function sendDecision(action: "answer" | "approve", value: unknown) {
    if (!run || !user) return;
    const owner = user.id;
    const id = run.run_id;
    await api(`/runs/${id}/${action}`, "POST", value);
    const state = await api<RunSnapshot>(`/runs/${id}`);
    if (currentUser.current === owner) setRun(state);
  }
  async function openIdea(idea: Idea) {
    setBusy(true);
    try {
      const versions = await api<
        {
          verdict: Verdict | null;
          input: RunSnapshot["input"];
          run_id?: string;
        }[]
      >(`/ideas/${idea.id}/versions`);
      setVersionChoices(versions as SavedVersion[]);
      const selected =
        [...versions].reverse().find((item) => item.verdict) ?? versions.at(-1);
      if (selected?.input.kind === "discover" && selected.run_id) {
        const saved = await api<RunSnapshot>(`/runs/${selected.run_id}`);
        setRun(saved);
        setVerdict(null);
        setEvents([]);
        setView("discover");
        return;
      }
      const result = selected?.verdict;
      if (selected) {
        setText(selected.input.idea.text);
        setCustomer(selected.input.idea.target_customer ?? "");
        setEffort(
          selected.input.idea.estimated_hours == null
            ? ""
            : String(selected.input.idea.estimated_hours),
        );
        setNiche(selected.input.idea.niche ?? "");
      }
      setVerdict(result ?? null);
      setTitle(selected?.input.idea.title ?? idea.title);
      setView("validate");
      setRun(null);
      setEvents([]);
      if (!result) setNotice("This idea does not have a completed result yet.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    try {
      await api("/auth/logout", "POST");
      setUser(null);
      setProfile(null);
      setVerdict(null);
      setRun(null);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (booting)
    return (
      <div className="loading">
        <Mark />
        <p>Opening your workspace…</p>
      </div>
    );
  if (!user)
    return (
      <div className="auth-layout">
        <div className="auth-story">
          <a className="brand" href="/">
            <Mark />
            IDEA<span>/</span>LAB
          </a>
          <span className="eyebrow">A BETTER STARTING POINT</span>
          <h1>
            Find the idea
            <br />
            worth your
            <br />
            <em>next chapter.</em>
          </h1>
          <p>
            Your skills. Your time. Evidence you can inspect.
            <br />A clearer way to choose what to build.
          </p>
          <div className="story-bottom">DISCOVER · VALIDATE · BUILD</div>
        </div>
        <div className="auth-side">
          <form className="auth-form" onSubmit={authenticate}>
            <span className="eyebrow">YOUR PROJECT WORKSPACE</span>
            <h2>
              {signUp ? "Make room for your next idea." : "Welcome back."}
            </h2>
            <p>
              {signUp
                ? "Create an account to save your profile and decisions."
                : "Pick up where your last good question left off."}
            </p>
            <label>
              Email address
              <input
                autoComplete="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label>
              Password
              <input
                autoComplete={signUp ? "new-password" : "current-password"}
                type="password"
                minLength={12}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
            <button className="primary" disabled={busy}>
              {busy
                ? "One moment…"
                : signUp
                  ? "Create account ↗"
                  : "Open workspace ↗"}
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setSignUp(!signUp);
                setError("");
              }}
            >
              {signUp
                ? "Already have an account? Sign in"
                : "New here? Create an account"}
            </button>
            <small>Passwords stay on the server as secure hashes.</small>
          </form>
        </div>
      </div>
    );

  const hours = profile
    ? profile.hours_per_week * profile.weeks_available * profile.team_size
    : 0;
  const running =
    run &&
    !["SUCCEEDED", "FAILED", "TIMED_OUT", "DECLINED", "CANCELLED"].includes(
      run.status,
    );
  return (
    <div className="app-layout">
      <aside className="sidebar">
        <a className="brand" href="/">
          <Mark />
          IDEA<span>/</span>LAB
        </a>
        <div className="workspace-label">PERSONAL WORKSPACE</div>
        <nav aria-label="Workspace">
          <button
            className={view === "profile" ? "active" : ""}
            onClick={() => setView("profile")}
          >
            <span>◈</span> Your profile
          </button>
          <button
            className={view === "validate" ? "active" : ""}
            onClick={() => setView("validate")}
          >
            <span>↗</span> Validate an idea
          </button>
          <button
            disabled={!discoverReady}
            className={view === "discover" ? "active" : ""}
            onClick={() => setView("discover")}
            title={
              discoverReady
                ? "Explore evidence-backed project hypotheses"
                : "Discovery is not ready yet"
            }
          >
            <span>⌖</span> Discover
            {!discoverReady && <span className="soon">NOT READY</span>}
          </button>
          <button
            className={view === "history" ? "active" : ""}
            onClick={() => setView("history")}
          >
            <span>◷</span> Your history
          </button>
        </nav>
        <div className="sidebar-note">
          <div className="orbit" aria-hidden="true">
            ✳
          </div>
          <h3>
            A good idea fits
            <br />
            its builder.
          </h3>
          <p>
            Keep your profile current.
            <br />
            Small changes can change
            <br />
            the right next step.
          </p>
        </div>
        <div className="account">
          <div className="avatar">{user.email.charAt(0).toUpperCase()}</div>
          <span title={user.email}>{user.email}</span>
          <button
            aria-label="Sign out"
            disabled={busy}
            onClick={() => {
              void logout();
            }}
          >
            ↪
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span>
            WORKSPACE <i>/</i>{" "}
            {view === "profile"
              ? "Your profile"
              : view === "history"
                ? "History"
                : view === "discover"
                  ? "Discover"
                  : "Validate"}
          </span>
          <span className="private-pill">◌ Private to you</span>
        </header>
        <main>
          {mode === "fixture" && (
            <div className="demo-banner">
              <b>Demonstration mode</b>
              <span>Uses sample evidence, not market research.</span>
            </div>
          )}
          {mode === "real" && (
            <div className="demo-banner">
              <b>Live evidence preview</b>
              <span>
                Scores are experimental. Review the cited sources before acting.
              </span>
            </div>
          )}
          {error && (
            <div className="error" role="alert">
              {error}
              <button onClick={() => setError("")} aria-label="Dismiss error">
                ×
              </button>
            </div>
          )}
          {notice && (
            <div className="notice" role="status">
              {notice}
              <button onClick={() => setNotice("")} aria-label="Dismiss notice">
                ×
              </button>
            </div>
          )}
          <div className="page-heading">
            <div>
              <span className="eyebrow">
                {view === "profile"
                  ? "START WITH YOU"
                  : view === "history"
                    ? "YOUR DECISION TRAIL"
                    : "FROM A HUNCH TO A DIRECTION"}
              </span>
              <h1>
                {view === "profile"
                  ? "Build around your strengths."
                  : view === "history"
                    ? "Every idea has a history."
                    : view === "discover"
                      ? "Find your next direction."
                      : "Is this your next good idea?"}
              </h1>
              <p>
                {view === "profile"
                  ? "Tell us what you bring, and what you have room for."
                  : view === "history"
                    ? "Revisit your ideas and the evidence behind each version."
                    : view === "discover"
                      ? "Explore a direction with your skills, time and cited evidence in view."
                      : "Put your idea to the test, with your time and goals in view."}
              </p>
            </div>
            {profile && (
              <div className="capacity">
                <strong>
                  {hours.toLocaleString()}
                  <small>h</small>
                </strong>
                <span>available capacity</span>
              </div>
            )}
          </div>
          {view === "profile" && (
            <form className="card profile-form" onSubmit={save}>
              <div className="section-top">
                <div>
                  <span className="eyebrow">BUILDER PROFILE</span>
                  <h2>A little context goes a long way.</h2>
                </div>
                <span className="version">
                  {profile ? `Version ${profile.version}` : "Not saved yet"}
                </span>
              </div>
              <label>
                Your skills
                <input
                  value={skillText}
                  onChange={(e) => setSkillText(e.target.value)}
                  placeholder="Python, React, design…"
                />
                <small>Separate skills with commas.</small>
              </label>
              <div className="form-grid">
                <label>
                  Hours per member / week
                  <input
                    type="number"
                    min="0.5"
                    max="168"
                    step="0.5"
                    required
                    value={draft.hours_per_week}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        hours_per_week: Number(e.target.value),
                      })
                    }
                  />
                </label>
                <label>
                  Weeks available
                  <input
                    type="number"
                    min="1"
                    max="104"
                    required
                    value={draft.weeks_available}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        weeks_available: Number(e.target.value),
                      })
                    }
                  />
                </label>
                <label>
                  Team members
                  <input
                    type="number"
                    min="1"
                    max="20"
                    required
                    value={draft.team_size}
                    onChange={(e) =>
                      setDraft({ ...draft, team_size: Number(e.target.value) })
                    }
                  />
                </label>
                <label>
                  Compute available
                  <select
                    value={draft.compute}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        compute: e.target.value as ProfileInput["compute"],
                      })
                    }
                  >
                    <option value="laptop">My laptop</option>
                    <option value="free_gpu">Free GPU access</option>
                    <option value="paid">Paid compute</option>
                  </select>
                </label>
              </div>
              <label>
                What are you building toward?
                <select
                  value={draft.goal}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      goal: e.target.value as ProfileInput["goal"],
                    })
                  }
                >
                  <option value="portfolio">A stronger portfolio</option>
                  <option value="course_project">A course project</option>
                  <option value="startup">A potential startup</option>
                </select>
              </label>
              <label>
                Topics you care about
                <input
                  value={interestText}
                  onChange={(e) => setInterestText(e.target.value)}
                  placeholder="Education, developer tools…"
                />
              </label>
              <div className="form-footer">
                <p>
                  Changes create a new profile version.
                  <br />
                  Past decisions keep their original context.
                </p>
                <button className="primary" disabled={busy}>
                  {busy ? "Saving…" : "Save profile ↗"}
                </button>
              </div>
            </form>
          )}
          {(view === "validate" || view === "discover") && (
            <>
              {versionChoices.length > 0 && (
                <section className="card" aria-label="Saved versions">
                  <h3>Saved versions</h3>
                  {versionChoices.map((v) => (
                    <button
                      key={v.version}
                      className="text-button"
                      disabled={!v.run_id || Boolean(running)}
                      onClick={() => {
                        if (v.run_id)
                          void openSavedRun(v.run_id).catch((e) =>
                            setError(errorMessage(e)),
                          );
                      }}
                    >
                      Version {v.version} · {v.verdict?.verdict ?? "No verdict"}
                    </button>
                  ))}
                </section>
              )}
              {view === "discover" && (
                <DiscoverIntake
                  disabled={
                    !profile || busy || Boolean(running) || !discoverReady
                  }
                  submit={discover}
                />
              )}
              {view === "validate" && (
                <div className="validate-grid">
                  <form className="card idea-form" onSubmit={validate}>
                    <span className="eyebrow">THE IDEA</span>
                    <h2>What do you want to build?</h2>
                    <label>
                      Give it a working name
                      <input
                        required
                        minLength={3}
                        maxLength={240}
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                        placeholder="A small, specific idea…"
                      />
                    </label>
                    <label>
                      The problem, the people, the approach
                      <textarea
                        required
                        minLength={10}
                        maxLength={12000}
                        rows={5}
                        value={text}
                        onChange={(e) => setText(e.target.value)}
                        placeholder="Who is it for? What is difficult today? How would your idea help?"
                      />
                    </label>
                    <div className="form-grid">
                      <label>
                        Target customer{" "}
                        <span className="optional">optional</span>
                        <input
                          maxLength={400}
                          minLength={2}
                          value={customer}
                          onChange={(e) => setCustomer(e.target.value)}
                          placeholder="Who would use this?"
                        />
                      </label>
                      <label>
                        Estimated effort (person-hours){" "}
                        <span className="optional">optional</span>
                        <input
                          type="number"
                          min={0}
                          step="any"
                          value={effort}
                          onChange={(e) => setEffort(e.target.value)}
                          placeholder="Total across your team"
                        />
                      </label>
                    </div>
                    <label>
                      Niche <span className="optional">optional</span>
                      <input
                        maxLength={120}
                        value={niche}
                        onChange={(e) => setNiche(e.target.value)}
                        placeholder="e.g. developer tools"
                      />
                    </label>
                    <div className="form-footer">
                      <small>
                        {profile
                          ? `Using profile version ${profile.version}`
                          : "Save your profile to begin."}
                      </small>
                      <button
                        className="primary"
                        disabled={!profile || busy || Boolean(running)}
                      >
                        {busy || running
                          ? "Working on your idea…"
                          : "Validate idea ↗"}
                      </button>
                    </div>
                  </form>
                  <aside className="context-card">
                    <span className="eyebrow">YOUR LENS</span>
                    <h3>
                      {profile?.goal === "startup"
                        ? "Startup potential"
                        : profile?.goal === "course_project"
                          ? "A course worth building"
                          : "Portfolio with purpose"}
                    </h3>
                    <p>
                      A verdict is about this idea
                      <br />
                      for <b>this builder</b>.
                    </p>
                    <dl>
                      <div>
                        <dt>Team</dt>
                        <dd>{profile?.team_size ?? "—"} members</dd>
                      </div>
                      <div>
                        <dt>Time</dt>
                        <dd>{profile?.weeks_available ?? "—"} weeks</dd>
                      </div>
                      <div>
                        <dt>Capacity</dt>
                        <dd>{hours} person-hours</dd>
                      </div>
                    </dl>
                    <button
                      className="text-button"
                      onClick={() => setView("profile")}
                    >
                      Edit your profile →
                    </button>
                  </aside>
                </div>
              )}
              {(run || events.length > 0) && (
                <section className="card timeline">
                  <div className="section-top">
                    <div>
                      <span className="eyebrow">
                        THE WORK BEHIND THE ANSWER
                      </span>
                      <h3>
                        {running ? "Following the evidence…" : "Run activity"}
                      </h3>
                    </div>
                    <span className="version">
                      {run?.status.replaceAll("_", " ").toLowerCase()}
                    </span>
                  </div>
                  {events.length ? (
                    <ol>
                      {events.map((item) => (
                        <li key={item.sequence}>
                          <span className="timeline-dot" />
                          <div>
                            <b>{item.agent.replaceAll("-", " ")}</b>
                            <p>{item.message}</p>
                          </div>
                          <small>{item.kind}</small>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="muted">
                      {running
                        ? "Waiting for the first event…"
                        : "Result loaded. Events are retained with your run."}
                    </p>
                  )}
                  <div className="spend">
                    {mode === "fixture"
                      ? "Fixture run · no model spend"
                      : `Recorded spend $${events
                          .filter((e) => e.kind === "spend")
                          .reduce((total, e) => total + (e.cost_usd ?? 0), 0)
                          .toFixed(4)}`}
                  </div>
                </section>
              )}
              {run && (
                <PendingDecision
                  key={`${run.run_id}:${run.status}`}
                  run={run}
                  send={sendDecision}
                />
              )}
              {view === "validate" && verdict && savedVerdict(verdict)}
              {view === "discover" && run?.discovery && (
                <DiscoveryResults
                  value={run.discovery}
                  renderVerdict={(value) => savedVerdict(value as Verdict)}
                />
              )}
            </>
          )}
          {view === "history" && (
            <>
              <TraceDashboard key={user?.id} />
              <CompareIdeas ideas={history} />
              <section className="card">
                <div className="section-top">
                  <h2>Your ideas</h2>
                  <span className="version">{history.length} saved</span>
                </div>
                {history.length === 0 ? (
                  <div className="empty">
                    <span>↗</span>
                    <h3>Your next idea starts here.</h3>
                    <p>
                      Validate an idea to keep its decisions and versions in
                      this workspace.
                    </p>
                    <button
                      className="primary"
                      onClick={() => setView("validate")}
                    >
                      Validate an idea
                    </button>
                  </div>
                ) : (
                  <div className="history-list">
                    {history.map((idea) => (
                      <button
                        key={idea.id}
                        onClick={() => {
                          void openIdea(idea);
                        }}
                      >
                        <span className="idea-icon">↗</span>
                        <span>
                          <b>{idea.title}</b>
                          <small>
                            {idea.source === "own"
                              ? "Your idea"
                              : "Discovered idea"}
                          </small>
                        </span>
                        <span>Open versions →</span>
                      </button>
                    ))}
                  </div>
                )}
              </section>
            </>
          )}
        </main>
        <footer className="page-footer">
          IDEA / LAB
          <span>Evidence you can inspect. Decisions you can revisit.</span>
        </footer>
      </div>
    </div>
  );
}
