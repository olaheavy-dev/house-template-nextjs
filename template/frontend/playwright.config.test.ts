// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

// Reads the Playwright config under different environment variables and returns whether its web
// server may reuse one that is already running (one entry per server, if a project adds more).
async function reuseSettings(env: { CI: string; PW_REUSE_SERVER?: string }) {
  vi.stubEnv("CI", env.CI);
  // undefined removes the variable, so "not set" is a case of its own.
  vi.stubEnv("PW_REUSE_SERVER", env.PW_REUSE_SERVER);
  vi.resetModules();
  const { default: config } = await import("./playwright.config");
  return [config.webServer].flat().map((server) => server?.reuseExistingServer);
}

afterEach(() => vi.unstubAllEnvs());

describe("playwright config: reusing a running server", () => {
  it("never reuses a running server by default", async () => {
    // CI is stubbed to "" (CI sets it for real, which would hide the default).
    expect(await reuseSettings({ CI: "" })).toEqual([false]);
  });

  it("reuses when asked, outside CI", async () => {
    expect(await reuseSettings({ CI: "", PW_REUSE_SERVER: "1" })).toEqual([true]);
  });

  it("never reuses in CI, even when asked", async () => {
    expect(await reuseSettings({ CI: "true", PW_REUSE_SERVER: "1" })).toEqual([false]);
  });

  it.each(["true", "0", ""])("leaves reuse off for PW_REUSE_SERVER=%j", async (value) => {
    expect(await reuseSettings({ CI: "", PW_REUSE_SERVER: value })).toEqual([false]);
  });
});
