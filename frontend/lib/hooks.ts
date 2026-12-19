"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { NetworkError } from "./api";

export interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  offline: boolean;
  refresh: () => Promise<void>;
  setData: (updater: T | null | ((prev: T | null) => T | null)) => void;
}

/**
 * Fetch once on mount (and whenever `deps` change). Keeps previous data while refreshing
 * so tables don't flash. `offline` becomes true when the backend cannot be reached.
 */
export function useAsync<T>(fetcher: () => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const refresh = useCallback(async () => {
    try {
      const result = await fetcherRef.current();
      setData(result);
      setError(null);
      setOffline(false);
    } catch (err) {
      if (err instanceof NetworkError) setOffline(true);
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, loading, error, offline, refresh, setData };
}

/**
 * Poll `fetcher` every `intervalMs` while `active` is true.
 * TEACHING POINT: the agent workflow runs as a backend background task, so the UI
 * polls the workflow state endpoint until the status is terminal.
 */
export function usePolling<T>(fetcher: () => Promise<T>, intervalMs: number, active: boolean, deps: unknown[] = []) {
  const state = useAsync(fetcher, deps);
  const { refresh } = state;

  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => {
      void refresh();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [active, intervalMs, refresh]);

  return state;
}

/** Small helper for fire-and-forget actions with a busy flag + error message. */
export function useAction<Args extends unknown[], R>(fn: (...args: Args) => Promise<R>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(
    async (...args: Args): Promise<R | undefined> => {
      setBusy(true);
      setError(null);
      try {
        return await fn(...args);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Action failed");
        return undefined;
      } finally {
        setBusy(false);
      }
    },
    [fn],
  );

  return { run, busy, error, clearError: () => setError(null) };
}
