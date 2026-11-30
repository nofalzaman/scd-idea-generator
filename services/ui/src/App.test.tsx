import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App, { VerdictCard } from "./App";
import type { Profile } from "./generated/Profile";
import type { Verdict } from "./generated/Verdict";
import fixture from "../../../data/fixtures/worked-example.json";
import example from "../../../docs/evidence/verdict-worked-example.json";

const profile = { ...fixture.profile, version: 3 } as Profile;
const verdict = { ...example, evidence: fixture.evidence } as Verdict;
const user = { id: profile.user_id, email: "student@example.invalid" };

class RecordedEvents {
  addEventListener() {}
  close() {}
}
beforeEach(() => {
  vi.stubGlobal("EventSource", RecordedEvents);
});

describe("student workspace", () => {
  it("ignores an old account's delayed profile response after logout", async () => {
    let finishOld!: (value: Response) => void;
    let profileRequests = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string) => {
        const path = input.replace("/api", "");
        if (path === "/auth/me") return Response.json(user);
        if (path === "/capabilities") return Response.json({ mode: "fixture" });
        if (path === "/auth/logout") return Response.json({ ok: true });
        if (path === "/auth/login")
          return Response.json({
            user: { id: "second-user", email: "other@example.invalid" },
          });
        if (path === "/profile") {
          profileRequests++;
          if (profileRequests === 1)
            return new Promise<Response>((resolve) => {
              finishOld = resolve;
            });
          return Response.json(
            { detail: "Save a profile first" },
            { status: 404 },
          );
        }
        return Response.json(
          { detail: "Unexpected fixture route" },
          { status: 500 },
        );
      }),
    );
    render(<App />);
    const actor = userEvent.setup();
    await actor.click(await screen.findByRole("button", { name: "Sign out" }));
    await screen.findByText("Welcome back.");
    await actor.type(
      screen.getByLabelText("Email address"),
      "other@example.invalid",
    );
    await actor.type(
      screen.getByLabelText("Password"),
      "second account password",
    );
    await actor.click(screen.getByRole("button", { name: /Open workspace/ }));
    await screen.findByText("Build around your strengths.");
    await act(async () => {
      finishOld(Response.json({ ...profile, skills: ["old-private-skill"] }));
    });
    expect(
      (screen.getByLabelText(/Your skills/) as HTMLInputElement).value,
    ).not.toContain("old-private-skill");
  });
  it("loads a saved profile and sends only editable fields, preserving comma-separated skills", async () => {
    let saved: Record<string, unknown> | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string, options?: RequestInit) => {
        const path = input.replace("/api", "");
        if (path === "/auth/me") return Response.json(user);
        if (path === "/capabilities") return Response.json({ mode: "fixture" });
        if (path === "/profile" && options?.method === "PUT") {
          saved = JSON.parse(String(options.body));
          return Response.json({ ...saved, user_id: user.id, version: 4 });
        }
        if (path === "/profile") return Response.json(profile);
        return Response.json(
          { detail: "Unexpected fixture route" },
          { status: 500 },
        );
      }),
    );
    render(<App />);
    await screen.findByText("Is this your next good idea?");
    const actor = userEvent.setup();
    await actor.click(screen.getByRole("button", { name: /Your profile/ }));
    const skills = screen.getByLabelText(/Your skills/);
    await actor.clear(skills);
    await actor.type(skills, "python, rust");
    await actor.click(screen.getByRole("button", { name: /Save profile/ }));
    await screen.findByRole("status");
    expect(saved?.skills).toEqual(["python", "rust"]);
    expect(saved).not.toHaveProperty("user_id");
    expect(saved).not.toHaveProperty("version");
    expect(screen.getByRole("status").textContent).toContain("version 4");
  });

  it("starts validation with an idempotency key and renders the returned cited fixture verdict", async () => {
    let request: RequestInit | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string, options?: RequestInit) => {
        const path = input.replace("/api", "");
        if (path === "/auth/me") return Response.json(user);
        if (path === "/capabilities") return Response.json({ mode: "fixture" });
        if (path === "/profile") return Response.json(profile);
        if (path === "/validate") {
          request = options;
          return Response.json(
            {
              run_id: verdict.run_id,
              idea_id: verdict.idea_id,
              status: "QUEUED",
              mode: "fixture",
            },
            { status: 202 },
          );
        }
        if (path === `/runs/${verdict.run_id}`)
          return Response.json({
            id: verdict.run_id,
            run_id: verdict.run_id,
            user_id: user.id,
            idea_id: verdict.idea_id,
            version: 1,
            status: "SUCCEEDED",
            input: {
              profile,
              idea: {
                title: "A scoped tool",
                text: "A small developer tool for API evidence.",
              },
            },
            result: verdict,
            error: null,
            pending: null,
            created_at: new Date().toISOString(),
          });
        return Response.json(
          { detail: "Unexpected fixture route" },
          { status: 500 },
        );
      }),
    );
    render(<App />);
    await screen.findByText("Is this your next good idea?");
    const actor = userEvent.setup();
    await actor.type(
      screen.getByLabelText("Give it a working name"),
      "A scoped tool",
    );
    await actor.type(
      screen.getByLabelText("The problem, the people, the approach"),
      "A small developer tool for API evidence.",
    );
    await actor.click(screen.getByRole("button", { name: /Validate idea/ }));
    const card = await screen.findByRole("region", { name: "Verdict card" });
    expect(within(card).getByText("GO")).toBeTruthy();
    expect(within(card).getByText("70.5")).toBeTruthy();
    expect(
      within(card).getByText(/sources and scores are synthetic/),
    ).toBeTruthy();
    expect(
      within(card)
        .getAllByRole("link", { name: /github/ })[0]
        .getAttribute("href"),
    ).toBe("https://example.org/fixture/0");
    expect(
      (request?.headers as Record<string, string>)["Idempotency-Key"],
    ).toBeTruthy();
    expect(request?.credentials).toBe("include");
  });

  it("explains missing evidence instead of inventing a score", () => {
    const insufficient = {
      ...verdict,
      verdict: "INSUFFICIENT_EVIDENCE",
      score: null,
      confidence: 0.2,
      missing: ["Need three independent sources on two platforms"],
      explanation: "Evidence is missing",
    } as Verdict;
    render(<VerdictCard value={insufficient} />);
    expect(screen.getByText("INSUFFICIENT EVIDENCE")).toBeTruthy();
    expect(
      screen.getByText("Need three independent sources on two platforms"),
    ).toBeTruthy();
    expect(screen.queryByText("70.5")).toBeNull();
  });

  it("keeps a rejected login on the sign-in screen without persisting a token", async () => {
    const storage = vi.spyOn(Storage.prototype, "setItem");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string) =>
        input.endsWith("/capabilities")
          ? Response.json({ mode: "fixture" })
          : Response.json(
              { detail: "Email or password is incorrect" },
              { status: 401 },
            ),
      ),
    );
    render(<App />);
    await screen.findByText("Welcome back.");
    const actor = userEvent.setup();
    await actor.type(
      screen.getByLabelText("Email address"),
      "student@example.invalid",
    );
    await actor.type(
      screen.getByLabelText("Password"),
      "a deliberately wrong password",
    );
    await actor.click(screen.getByRole("button", { name: /Open workspace/ }));
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain(
        "Email or password is incorrect",
      ),
    );
    expect(storage).not.toHaveBeenCalled();
  });
});
