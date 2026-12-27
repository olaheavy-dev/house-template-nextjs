// @vitest-environment node
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";

import * as csp from "@/lib/csp";

import { config, proxy } from "./proxy";

vi.mock("@/lib/csp", async (original) => {
  const actual = await original<typeof csp>();
  return {
    ...actual,
    usesNonce: (pathname: string) => actual.usesNonce(pathname, ["/account"]),
  };
});

function policyOf(response: Response) {
  return response.headers.get("content-security-policy") ?? "";
}

describe("the proxy", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("sets the static policy on an ordinary page", () => {
    const response = proxy(new NextRequest("http://app.test/"));
    expect(policyOf(response)).toContain("script-src 'self' 'unsafe-inline'");
    expect(policyOf(response)).not.toContain("nonce-");
  });

  it("gives a nonce page a fresh nonce, in the response and in the request Next.js renders", () => {
    const first = proxy(new NextRequest("http://app.test/account/billing"));
    const second = proxy(new NextRequest("http://app.test/account"));
    const nonce = policyOf(first).match(/'nonce-([^']+)'/)?.[1];
    expect(nonce).toBeTruthy();
    expect(policyOf(second)).not.toContain(nonce);
    // NextResponse.next({ request }) passes overridden request headers on this way.
    expect(first.headers.get("x-middleware-request-content-security-policy")).toBe(policyOf(first));
  });

  it("adds CSP_CONNECT_SRC's origins, read per request", () => {
    vi.stubEnv("CSP_CONNECT_SRC", "https://files.example.com");
    expect(policyOf(proxy(new NextRequest("http://app.test/")))).toContain(
      "connect-src 'self' https://files.example.com",
    );
  });

  it.each(["/", "/courses/42", "/apiary", "/account"])("runs for the page %s", (url) => {
    expect(unstable_doesMiddlewareMatch({ config, url })).toBe(true);
  });

  it.each(["/api", "/api/v1/me", "/_next/static/chunks/a.js", "/_next/image", "/favicon.ico"])(
    "skips %s, which isn't a page",
    (url) => {
      expect(unstable_doesMiddlewareMatch({ config, url })).toBe(false);
    },
  );

  it.each([
    ["next/link's prefetch", { "next-router-prefetch": "1" }],
    ["a purpose: prefetch request", { purpose: "prefetch" }],
  ])("skips %s, as the Next.js CSP guide does", (_, headers: Record<string, string>) => {
    expect(unstable_doesMiddlewareMatch({ config, url: "/", headers })).toBe(false);
  });

  // A browser may later show this response as the page, so it needs the policy. In our check,
  // Chromium 156 sent Sec-Purpose and no purpose header for <link rel="prefetch"> and for
  // speculation rules, and showed the prefetched response on the click.
  it("runs for a browser's own prefetch of a document (Sec-Purpose)", () => {
    const headers = { "sec-purpose": "prefetch" };
    expect(unstable_doesMiddlewareMatch({ config, url: "/", headers })).toBe(true);
  });
});
