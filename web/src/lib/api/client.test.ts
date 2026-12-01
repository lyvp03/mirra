// WF-01: problem+json becomes an ApiError and a message a person can read.
import { createTranslator } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import { z } from "zod";

import en from "../../../messages/en.json";
import vi_ from "../../../messages/vi.json";
import { createApiClient } from "./client";
import { ApiError, errorMessage } from "./errors";

function answering(status: number, body: unknown) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return vi.fn<typeof fetch>(async () => new Response(status === 204 ? null : text, { status }));
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => null,
    (caught: unknown) => caught,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

describe("createApiClient", () => {
  it("sends JSON with the cookie to the base address", async () => {
    const fetcher = answering(200, { total: 1 });
    const client = createApiClient("/api/v1", fetcher);

    const result = await client.request("/orders", { method: "POST", body: { qty: 2 } });

    expect(result).toEqual({ total: 1 });
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/v1/orders");
    expect(init).toMatchObject({ method: "POST", credentials: "include", body: '{"qty":2}' });
    expect(init?.headers).toMatchObject({ "Content-Type": "application/json" });
  });

  it("lets the browser set the content type of an upload", async () => {
    const fetcher = answering(204, null);

    const result = await createApiClient("", fetcher).request("/photos", {
      method: "POST",
      body: new FormData(),
    });

    expect(result).toBeUndefined();
    expect(fetcher.mock.calls[0][1]?.headers).not.toHaveProperty("Content-Type");
  });

  it("turns a problem document into an ApiError", async () => {
    const problem = {
      code: "OUT_OF_STOCK",
      status: 409,
      title: "Out of stock",
      errors: [{ field: "lines[0].quantity", message: "exceeds stock" }],
      available: 0,
    };

    const error = await failure(createApiClient("", answering(409, problem)).request("/orders"));

    expect(error.code).toBe("OUT_OF_STOCK");
    expect(error.status).toBe(409);
    expect(error.fieldErrors[0].field).toBe("lines[0].quantity");
    expect(error.problem.available).toBe(0);
  });

  it.each([
    ["a proxy page", "<html>Bad gateway</html>"],
    ["another JSON", { message: "no" }],
  ])("calls %s an internal error", async (_name, body) => {
    const error = await failure(createApiClient("", answering(502, body)).request("/x"));
    expect(error).toMatchObject({ code: "INTERNAL_ERROR", status: 502 });
  });

  it("reports an unreachable server", async () => {
    const client = createApiClient("", async () => {
      throw new TypeError("fetch failed");
    });

    expect((await failure(client.request("/x"))).code).toBe("NETWORK_ERROR");
  });

  it("fails when the answer does not have the expected shape", async () => {
    const client = createApiClient("", answering(200, { price: "99" }));

    const call = client.request("/x", { schema: z.object({ price: z.number() }) });

    await expect(call).rejects.toThrow();
  });
});

describe("errorMessage", () => {
  const vietnamese = createTranslator({ locale: "vi", messages: vi_, namespace: "errors" });
  const english = createTranslator({ locale: "en", messages: en, namespace: "errors" });

  it("speaks the user's language", () => {
    const error = new ApiError("INVALID_CREDENTIALS", 401);

    expect(errorMessage(vietnamese, error)).toBe("Email hoặc mật khẩu không đúng.");
    expect(errorMessage(english, error)).toBe("Wrong e-mail or password.");
  });

  it.each([new ApiError("SOMETHING_NEW", 418), new Error("bug")])(
    "falls back for %s",
    (error) => {
      expect(errorMessage(english, error)).toBe(en.errors.INTERNAL_ERROR);
    },
  );
});
