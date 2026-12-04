type Observation = { kind: string; data?: unknown };

export function modelCostLabel(events: Observation[]): string {
  const steps = events.filter((event) => event.kind === "spend");
  if (!steps.length) return "No model cost observations";
  let measured = 0;
  let known = 0;
  for (const step of steps) {
    const data = step.data;
    if (typeof data !== "object" || data === null || Array.isArray(data))
      continue;
    const value = data as Record<string, unknown>;
    if (
      value.cost_measured === true &&
      typeof value.cost_usd === "number" &&
      Number.isFinite(value.cost_usd) &&
      value.cost_usd >= 0
    ) {
      measured += 1;
      known += value.cost_usd;
    }
  }
  const missing = steps.length - measured;
  if (!measured) return "Model cost unmeasured";
  const label = `Measured additional model cost $${known.toFixed(4)}`;
  return missing
    ? `${label} · ${missing} step${missing === 1 ? "" : "s"} unmeasured`
    : label;
}
