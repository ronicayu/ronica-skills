import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { usePoll } from "@/lib/hooks";

const load = vi.fn<(signal: AbortSignal) => Promise<string>>();
const settle = () => act(() => vi.advanceTimersByTimeAsync(0));
const show = (state: "hidden" | "visible") =>
  act(async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
    document.dispatchEvent(new Event("visibilitychange"));
  });

beforeEach(() => {
  vi.useFakeTimers();
  load.mockReset().mockResolvedValue("old");
});
afterEach(() => vi.restoreAllMocks());

async function hiddenFor(ms: number) {
  const { result } = renderHook(() => usePoll(load, 30_000, "k"));
  await settle();
  await show("hidden");
  await act(() => vi.advanceTimersByTimeAsync(ms));
  expect(load).toHaveBeenCalledTimes(1);
  return result;
}

it("says that it updates when the page comes back with old data, until the reply", async () => {
  const result = await hiddenFor(25 * 60_000);
  let answer = (_: string) => {};
  load.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
  await show("visible");
  expect(result.current).toMatchObject({ data: "old", updating: true });
  answer("new");
  await settle();
  expect(result.current).toMatchObject({ data: "new", updating: false });
});

it("shows the error in place of the update when the read fails", async () => {
  const result = await hiddenFor(25 * 60_000);
  load.mockRejectedValueOnce(new Error("no answer"));
  await show("visible");
  await settle();
  expect(result.current).toMatchObject({ data: "old", updating: false, error: { message: "no answer" } });
});

it("says nothing after a short look at another tab", async () => {
  const result = await hiddenFor(10_000);
  load.mockReturnValueOnce(new Promise(() => {}));
  await show("visible");
  expect(result.current.updating).toBe(false);
});
