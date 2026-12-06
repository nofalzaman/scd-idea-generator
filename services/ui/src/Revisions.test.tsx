import { expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CompareIdeas, RevisionActions } from "./Revisions";
import type { Verdict } from "./generated/Verdict";
import example from "../../../docs/evidence/verdict-worked-example.json";
import fixture from "../../../data/fixtures/worked-example.json";
const verdict = { ...example, evidence: fixture.evidence } as Verdict;

it("applies edited idea inputs without submitting hypothetical score targets", async () => {
  let submitted: Record<string, unknown> | undefined;
  const started = vi.fn(async () => {});
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, options?: RequestInit) => {
      if (input.includes("/evaluation"))
        return Response.json({
          idea: {
            title: "Original project",
            text: "A concrete scoped project",
            estimated_hours: 1000,
          },
          input: fixture,
          original_scores: fixture.scores,
        });
      submitted = JSON.parse(String(options?.body));
      return Response.json({
        run_id: "new-run",
        status: "QUEUED",
        mode: "real",
      });
    }),
  );
  render(<RevisionActions verdict={verdict} started={started} />);
  const effort = await screen.findByLabelText("Revised person-hours");
  await userEvent.clear(effort);
  await userEvent.type(effort, "20");
  await userEvent.click(
    screen.getByRole("button", { name: /Evaluate as a new version/ }),
  );
  await waitFor(() => expect(started).toHaveBeenCalledWith("new-run"));
  expect((submitted?.idea as Record<string, unknown>).estimated_hours).toBe(20);
  expect(submitted?.base_run_id).toBe(verdict.run_id);
  expect(submitted).not.toHaveProperty("scores");
});

it("compares all six dimensions and renders missing scores as abstentions", async () => {
  const left = {
    run_id: "left",
    version: 1,
    input: {
      idea: { title: "First" },
      profile: { version: 1, goal: "portfolio" },
    },
    result: verdict,
  };
  const right = {
    ...left,
    run_id: "right",
    version: 2,
    input: { ...left.input, idea: { title: "Second" } },
    result: {
      ...verdict,
      scores: verdict.scores.map((s) => ({ ...s, score: null, confidence: 0 })),
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      if (input.includes("/ideas/a/versions"))
        return Response.json([{ version: 1, run_id: "left", verdict }]);
      if (input.includes("/ideas/b/versions"))
        return Response.json([{ version: 2, run_id: "right", verdict }]);
      return Response.json({ left, right });
    }),
  );
  render(
    <CompareIdeas
      ideas={[
        { id: "a", title: "First" },
        { id: "b", title: "Second" },
      ]}
    />,
  );
  await userEvent.selectOptions(screen.getByLabelText("First idea"), "a");
  await userEvent.selectOptions(screen.getByLabelText("Second idea"), "b");
  await screen.findByRole("option", { name: /Version 2/ });
  await userEvent.selectOptions(screen.getByLabelText("First version"), "left");
  await userEvent.selectOptions(
    screen.getByLabelText("Second version"),
    "right",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Compare six dimensions" }),
  );
  await screen.findByRole("table");
  expect(screen.getAllByRole("row")).toHaveLength(7);
  expect(
    screen
      .getAllByRole("cell")
      .filter((c) => c.textContent?.startsWith("Abstained")),
  ).toHaveLength(6);
});

it("keeps challenge disabled until a saved source is selected", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        idea: { title: "Project", text: "A scoped project idea" },
        input: fixture,
        original_scores: fixture.scores,
      }),
    ),
  );
  render(<RevisionActions verdict={verdict} started={vi.fn(async () => {})} />);
  await screen.findByLabelText("Revised name");
  await userEvent.click(screen.getByText("Challenge a scored claim"));
  expect(
    (
      screen.getByRole("button", {
        name: /Ask the critic/,
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  await userEvent.click(screen.getAllByRole("checkbox")[0]);
  expect(
    (
      screen.getByRole("button", {
        name: /Ask the critic/,
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(false);
});
