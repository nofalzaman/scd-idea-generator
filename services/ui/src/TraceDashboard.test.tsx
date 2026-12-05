import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TraceDashboard } from "./TraceDashboard";

const measured = {
  records: 12,
  runs: 2,
  calls: 3,
  cost_measurements: 0,
  observed_cost_usd: null,
  cache_lookups: 0,
  cache_hit_rate: null,
  truncated: false,
  agents: {},
  fallbacks_used: 2,
  fallback_unavailable: 0,
  approval_requests: 3,
  approvals: 1,
  declines: 2,
  blocked_injections: 4,
};

describe("workflow observation counters", () => {
  it("shows recorded decisions and preserves zero separately from unknown cost", async () => {
    const fetch = vi.fn(async () => Response.json(measured));
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<TraceDashboard />);
    await userEvent.click(
      screen.getByRole("button", { name: "Load my metrics" }),
    );
    await screen.findByText("Fallbacks used");
    const values = [...container.querySelectorAll("dl dt")].map((term) => [
      term.textContent,
      term.nextElementSibling?.textContent,
    ]);
    expect(values).toEqual([
      ["Fallbacks used", "2"],
      ["Fallbacks unavailable", "0"],
      ["Approval requests", "3"],
      ["Approvals recorded", "1"],
      ["Declines recorded", "2"],
      ["Blocked instructions", "4"],
    ]);
    expect(screen.getByText(/Observed cost unmeasured/)).toBeTruthy();
    expect(fetch).toHaveBeenCalledWith(
      "/api/metrics",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("does not invent zero for missing or invalid observations", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          ...measured,
          fallbacks_used: null,
          fallback_unavailable: -1,
          approval_requests: 1.5,
          approvals: undefined,
          declines: "0",
          blocked_injections: undefined,
        }),
      ),
    );
    const { container } = render(<TraceDashboard />);
    await userEvent.click(
      screen.getByRole("button", { name: "Load my metrics" }),
    );
    await screen.findByText("Fallbacks used");
    expect(
      [...container.querySelectorAll("dl dd")].map((node) => node.textContent),
    ).toEqual(Array(6).fill("unmeasured"));
  });

  it("removes stale counters when a new request fails", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(Response.json(measured))
      .mockResolvedValueOnce(
        Response.json({ detail: "Metrics unavailable" }, { status: 503 }),
      );
    vi.stubGlobal("fetch", fetch);
    render(<TraceDashboard />);
    const actor = userEvent.setup();
    await actor.click(screen.getByRole("button", { name: "Load my metrics" }));
    await screen.findByText("Fallbacks used");
    await actor.click(screen.getByRole("button", { name: "Load my metrics" }));
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "Metrics unavailable",
    );
    expect(screen.queryByText("Fallbacks used")).toBeNull();
  });
});
