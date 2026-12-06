import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

class RecordedEvents {
  addEventListener() {}
  close() {}
}
vi.stubGlobal("EventSource", RecordedEvents);
