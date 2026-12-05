import assert from "node:assert/strict";
import test from "node:test";

import { proxyRequest } from "../functions/_lib/proxy.js";

test("proxies the API path and query to the configured Render origin", async () => {
  let forwarded;
  const response = await proxyRequest(
    new Request("https://airindex.example/api/v1/cities/delhi/daily?days=7"),
    "https://india-aqi-api.example",
    async (request) => {
      forwarded = request;
      return Response.json({ city: "delhi" }, { status: 200 });
    },
  );

  assert.equal(forwarded.url, "https://india-aqi-api.example/api/v1/cities/delhi/daily?days=7");
  assert.equal(forwarded.method, "GET");
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { city: "delhi" });
});

test("does not forward write methods to the read-only API", async () => {
  let called = false;
  const response = await proxyRequest(
    new Request("https://airindex.example/api/v1/cities", { method: "POST" }),
    "https://india-aqi-api.example",
    async () => {
      called = true;
      return new Response(null);
    },
  );

  assert.equal(response.status, 405);
  assert.equal(response.headers.get("allow"), "GET, HEAD");
  assert.equal(called, false);
});

test("fails clearly when the upstream origin is not configured", async () => {
  const response = await proxyRequest(
    new Request("https://airindex.example/healthz"),
    undefined,
    async () => new Response(null),
  );

  assert.equal(response.status, 500);
  assert.equal(await response.text(), "API_ORIGIN is not configured");
});
