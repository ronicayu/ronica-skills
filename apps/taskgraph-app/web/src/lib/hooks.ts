import { useCallback, useEffect, useRef, useState } from "react";

export function isVisible(): boolean {
  return document.visibilityState === "visible";
}

export interface Polled<T> {
  data: T | null;
  error: Error | null;
  updatedAt: number | null;
  reload: () => void;
}

// Loads at once, then every intervalMs while the page is visible. A hidden page makes no request at all.
// A call that is still running is not started again, so a slow provider is never aborted by the next tick.
export function usePoll<T>(load: (signal: AbortSignal) => Promise<T>, intervalMs: number | null, key: string, enabled = true): Polled<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const loader = useRef(load);
  loader.current = load;
  const run = useRef<() => void>(() => {});

  useEffect(() => {
    let alive = true;
    let busy = false;
    let seq = 0;
    let timer: ReturnType<typeof setInterval> | undefined;
    let ctrl: AbortController | undefined;

    const once = async () => {
      if (busy || !alive) return;
      busy = true;
      const mine = ++seq;
      const own = (ctrl = new AbortController());
      try {
        const next = await loader.current(own.signal);
        if (alive && mine === seq) {
          setData(next);
          setError(null);
          setUpdatedAt(Date.now());
        }
      } catch (e) {
        if (alive && mine === seq && !own.signal.aborted) setError(e instanceof Error ? e : new Error(String(e)));
      } finally {
        if (mine === seq) busy = false;
      }
    };
    const stop = () => {
      clearInterval(timer);
      timer = undefined;
      seq++;
      busy = false;
      ctrl?.abort();
    };
    const start = () => {
      stop();
      void once();
      if (intervalMs) timer = setInterval(() => void once(), intervalMs);
    };
    const onVisibility = () => (isVisible() && enabled ? start() : stop());

    run.current = () => void once();
    if (enabled && isVisible()) start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      alive = false;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [intervalMs, key, enabled]);

  const reload = useCallback(() => run.current(), []);
  return { data, error, updatedAt, reload };
}

export function useNow(everyMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(timer);
  }, [everyMs]);
  return now;
}

export function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}
