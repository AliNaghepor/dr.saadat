import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, apiRequest } from "./api-client";

test("apiRequest sends credentialed GET requests and returns JSON", async () => {
  const originalFetch = globalThis.fetch;
  let received: RequestInit | undefined;
  globalThis.fetch = async (_input, init) => {
    received = init;
    return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "content-type": "application/json" } });
  };
  try {
    assert.deepEqual(await apiRequest<{ok:boolean}>("/api/v1/health/live/"), {ok:true});
    assert.equal(received?.method, "GET");
    assert.equal(received?.credentials, "include");
    assert.ok(received?.headers instanceof Headers);
  } finally { globalThis.fetch = originalFetch; }
});

test("apiRequest converts the documented error envelope to ApiError", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({
    error: { code: "VALIDATION_ERROR", message: "Request validation failed.", details: [{ field: "mobile", code: "invalid", message: "Enter a valid mobile number." }] }
  }), { status: 400, headers: { "content-type": "application/json" } });
  try {
    await assert.rejects(apiRequest("/api/v1/patients/"), (error: unknown) => {
      if (!(error instanceof ApiError)) return false;
      assert.equal(error.status, 400);
      assert.equal(error.code, "VALIDATION_ERROR");
      assert.equal(error.details[0].field, "mobile");
      return true;
    });
  } finally { globalThis.fetch = originalFetch; }
});
