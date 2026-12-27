import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getJson } from "@/lib/api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const load = vi.fn<() => Promise<Response>>();

beforeEach(() => {
  vi.useFakeTimers();
  load.mockReset();
  vi.stubGlobal("fetch", load);
});
afterEach(() => vi.unstubAllGlobals());

const outcome = async (signal?: AbortSignal) => {
  const got = getJson("api/x", signal).then((data) => ({ data }), (error: Error) => ({ error }));
  await vi.runAllTimersAsync();
  return got;
};

it("tries a lost connection and a proxy error again", async () => {
  load.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(new Response("bad gateway", { status: 502 })).mockResolvedValueOnce(json({ ok: 1 }));
  expect(await outcome()).toEqual({ data: { ok: 1 } });
});

it("gives up after three tries", async () => {
  load.mockRejectedValue(new TypeError("Failed to fetch"));
  expect(await outcome()).toHaveProperty("error");
  expect(load).toHaveBeenCalledTimes(3);
});

it.each([
  ["a problem that the server names", 502, { error: "project_error", message: "m" }],
  ["a refusal", 404, {}],
])("does not repeat %s", async (_name, status, body) => {
  load.mockResolvedValue(json(body, status));
  expect(await outcome()).toHaveProperty("error");
  expect(load).toHaveBeenCalledTimes(1);
});

it("stops when the page no longer wants the reply", async () => {
  const ctrl = new AbortController();
  load.mockImplementation(async () => {
    setTimeout(() => ctrl.abort(), 100);
    throw new TypeError("Failed to fetch");
  });
  expect(await outcome(ctrl.signal)).toHaveProperty("error");
  expect(load).toHaveBeenCalledTimes(1);
});

it("ends a read that gets no reply, and does not repeat it", async () => {
  const limit = new AbortController();
  vi.spyOn(AbortSignal, "timeout").mockReturnValue(limit.signal);
  load.mockImplementation((...[, init]: unknown[]) => new Promise((_, reject) => (init as RequestInit).signal!.addEventListener("abort", () => reject((init as RequestInit).signal!.reason))));
  setTimeout(() => limit.abort(new DOMException("late", "TimeoutError")), 100);
  expect(await outcome(new AbortController().signal)).toHaveProperty("error.name", "TimeoutError");
  expect(load).toHaveBeenCalledTimes(1);
  vi.restoreAllMocks();
});
