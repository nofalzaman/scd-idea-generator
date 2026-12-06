import { beforeEach, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DiscoverIntake, DiscoveryResults } from "./Discover";
import App from "./App";
import type { DiscoveryResult } from "./generated/DiscoveryResult";
import fixture from "../../../data/fixtures/worked-example.json";

const result: DiscoveryResult = {
  candidates: [
    {
      idea: {
        title: "A transport-test hypothesis",
        text: "A scoped student project",
        niche: "general",
      },
      gap_evidence_ids: [fixture.evidence[0].evidence_id],
      rationale: "A labelled fixture premise, not market evidence",
      validation_run_id: "child-declined",
      hypothesis: true,
    },
  ],
  evidence: fixture.evidence,
  debate_rounds: 1,
  missing: [],
  dropped: [],
};
beforeEach(() => {
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener() {}
      close() {}
    },
  );
});
it("supports a general search without manufacturing a topic", async () => {
  const submit = vi.fn(async () => {});
  render(<DiscoverIntake disabled={false} submit={submit} />);
  await userEvent.click(screen.getByRole("button", { name: /Discover ideas/ }));
  expect(submit).toHaveBeenCalledWith("General student project ideas");
});
it("shows a declined child as no verdict instead of NO-GO", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ status: "DECLINED", result: null })),
  );
  const renderVerdict = vi.fn(() => <p>A verdict</p>);
  render(<DiscoveryResults value={result} renderVerdict={renderVerdict} />);
  await screen.findByText(/Validation ended DECLINED/);
  expect(renderVerdict).not.toHaveBeenCalled();
  expect(screen.queryByText("NO-GO")).toBeNull();
  await userEvent.click(screen.getByText("Why this idea was proposed"));
  expect(screen.getByRole("link").getAttribute("href")).toBe(
    fixture.evidence[0].url,
  );
});
it("explains an empty search without loading fabricated validations", () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  render(
    <DiscoveryResults
      value={{
        ...result,
        candidates: [],
        missing: ["A premise could not be verified"],
      }}
      renderVerdict={() => <p>A verdict</p>}
    />,
  );
  expect(screen.getByText("A premise could not be verified")).toBeTruthy();
  expect(screen.getByText(/No verified ideas survived/)).toBeTruthy();
  expect(fetcher).not.toHaveBeenCalled();
});
it("starts Discover through the authenticated run path and renders its empty result", async () => {
  let request: Record<string, unknown> | undefined;
  const profile = { ...fixture.profile, version: 1 };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, options?: RequestInit) => {
      const path = input.replace("/api", "");
      if (path === "/capabilities")
        return Response.json({ mode: "real", discover: true });
      if (path === "/auth/me")
        return Response.json({
          id: profile.user_id,
          email: "student@example.invalid",
        });
      if (path === "/profile") return Response.json(profile);
      if (path === "/discover") {
        request = JSON.parse(String(options?.body));
        expect(
          (options?.headers as Record<string, string>)["Idempotency-Key"],
        ).toBeTruthy();
        return Response.json({
          run_id: "parent",
          idea_id: "parent-idea",
          status: "QUEUED",
          mode: "real",
        });
      }
      if (path === "/runs/parent")
        return Response.json({
          run_id: "parent",
          status: "SUCCEEDED",
          result: null,
          discovery: {
            ...result,
            candidates: [],
            missing: ["More independent evidence is needed"],
          },
        });
      return Response.json(
        { detail: "Unexpected fixture route" },
        { status: 500 },
      );
    }),
  );
  render(<App />);
  await screen.findByText("Is this your next good idea?");
  await userEvent.click(screen.getByRole("button", { name: /Discover$/ }));
  await userEvent.type(
    screen.getByLabelText(/Niche or topic/),
    "Developer tools",
  );
  await userEvent.click(screen.getByRole("button", { name: /Discover ideas/ }));
  await screen.findByText("More independent evidence is needed");
  await waitFor(() => expect(request?.title).toBe("Developer tools"));
});
