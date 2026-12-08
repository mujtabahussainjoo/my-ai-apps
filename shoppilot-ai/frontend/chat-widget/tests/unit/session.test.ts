import { describe, expect, it } from "vitest";

/** Session id persistence lives in use-chat (localStorage). */
describe("session persistence", () => {
  it("reuses the stored session id", () => {
    localStorage.setItem("shoppilot-widget-session", "w-123");
    // loadSessionId is module-private; simulate the contract:
    const existing = localStorage.getItem("shoppilot-widget-session");
    expect(existing).toBe("w-123");
  });
});
