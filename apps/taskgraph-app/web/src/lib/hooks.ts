import { useCallback, useEffect, useRef, useState } from "react";

export function isVisible(): boolean {
  return document.visibilityState === "visible";
}

export interface Polled<T> {
  data: T | null;
  error: Error | null;
  /** What is on screen is older than OLD_MS, and a newer reply is on its way: the page was hidden, or the device slept. */
  updating: boolean;
  reload: () => void;
}

const OLD_MS = 60_000;

// Loads at once, then every intervalMs while the page is visible. A hidden page makes no request at all.
// A call that is still running is not started again, so a slow provider is never aborted by the next tick.
export function usePoll<T>(load: (signal: AbortSignal) => Promise<T>, intervalMs: number | null, key: string, enabled = true): Polled<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [updating, setUpdating] = useState(false);
  const loadedAt = useRef<number | null>(null);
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
      setUpdating(loadedAt.current !== null && Date.now() - loadedAt.current > OLD_MS);
      const mine = ++seq;
      const own = (ctrl = new AbortController());
      try {
        const next = await loader.current(own.signal);
        if (alive && mine === seq) {
          loadedAt.current = Date.now();
          setData(next);
          setError(null);
        }
      } catch (e) {
        if (alive && mine === seq && !own.signal.aborted) setError(e instanceof Error ? e : new Error(String(e)));
      } finally {
        if (alive && mine === seq) {
          busy = false;
          setUpdating(false);
        }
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
  return { data, error, updating, reload };
}

export function useNow(everyMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(timer);
  }, [everyMs]);
  return now;
}

export interface Many<T> {
  data: Record<string, T>;
  errors: Record<string, Error>;
}

export interface PolledMany<T> extends Many<T> {
  updating: boolean;
  reload: () => void;
}

/** Polls the same thing for several projects. Each one shows when it answers; one that fails keeps its last data. */
export function usePollMany<T>(names: string[], load: (name: string, signal: AbortSignal) => Promise<T>, intervalMs: number | null, key: string): PolledMany<T> {
  const [many, setMany] = useState<Many<T>>({ data: {}, errors: {} });
  const { updating, reload } = usePoll<null>(
    async (signal) => {
      const one = async (name: string) => {
        try {
          const found = await load(name, signal);
          if (!signal.aborted) setMany(({ data, errors: { [name]: _, ...errors } }) => ({ data: { ...data, [name]: found }, errors }));
        } catch (e) {
          if (!signal.aborted) setMany(({ data, errors }) => ({ data, errors: { ...errors, [name]: e instanceof Error ? e : new Error(String(e)) } }));
        }
      };
      await Promise.all(names.map(one));
      return null;
    },
    intervalMs,
    `${key}:${names.join("\n")}`,
    names.length > 0,
  );
  return { ...many, updating, reload };
}
