import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PendingDecision } from "./PendingDecision";
import type { RunSnapshot } from "./generated/RunSnapshot";

function waiting(
  status: RunSnapshot["status"],
  pending: Record<string, unknown>,
): RunSnapshot {
  return { run_id: "run-1", status, pending } as RunSnapshot;
}

describe("persisted run decisions", () => {
  it("sends an explicit decline once without approving by default", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    render(
      <PendingDecision
        run={waiting("WAITING_APPROVAL", {
          message: "Additional analysis needs your approval.",
        })}
        send={send}
      />,
    );
    const actor = userEvent.setup();
    await actor.click(screen.getByRole("button", { name: "Decline" }));
    expect(send).toHaveBeenCalledExactlyOnceWith("approve", {
      approved: false,
    });
    expect(
      (
        screen.getByRole("button", {
          name: "Approve analysis",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("Decision sent");
  });

  it("asks only the missing field and preserves a zero effort answer", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    render(
      <PendingDecision
        run={waiting("WAITING_CLARIFICATION", { fields: ["estimated_hours"] })}
        send={send}
      />,
    );
    expect(screen.queryByLabelText("Target customer")).toBeNull();
    const actor = userEvent.setup();
    await actor.type(
      screen.getByRole("spinbutton", { name: /Estimated total build effort/ }),
      "0",
    );
    await actor.click(
      screen.getByRole("button", { name: "Continue validation" }),
    );
    expect(send).toHaveBeenCalledExactlyOnceWith("answer", {
      estimated_hours: 0,
    });
  });

  it("shows a failed request and permits a deliberate retry", async () => {
    const send = vi.fn().mockRejectedValueOnce(new Error("Decision expired"));
    render(
      <PendingDecision run={waiting("WAITING_APPROVAL", {})} send={send} />,
    );
    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Approve analysis" }));
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain(
        "Decision expired",
      ),
    );
    expect(
      (
        screen.getByRole("button", {
          name: "Approve analysis",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });
});
