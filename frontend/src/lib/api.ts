"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// In production the API shares the website's address unless this names another one.
const BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  (process.env.NODE_ENV === "production" ? "" : "http://localhost:8000")
).replace(/\/$/, "");
const TIMEOUT_MS = 12_000;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function request<T>(
  path: string,
  signal: AbortSignal,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}/api/v1${path}`, {
      ...init,
      signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
  } catch (cause) {
    if (signal.aborted) throw cause;
    throw new ApiError("TerpSpace can't be reached. Check your connection and try again.", 0);
  }
  if (response.status === 204) return undefined as T;
  if (response.ok) return (await response.json()) as T;
  const body = await response.json().catch(() => null);
  throw new ApiError(
    body?.error?.message ?? "Something went wrong while loading the schedule.",
    response.status,
  );
}

interface State<T> {
  path: string | null;
  data: T | null;
  error: ApiError | null;
}

export interface Loaded<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/** Fetch a path, refetching when it changes, on reload, or on an interval while visible. */
export function useApi<T>(path: string | null, refreshMs?: number): Loaded<T> {
  const [state, setState] = useState<State<T>>({ path: null, data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [settled, setSettled] = useState(-1);
  const loadedAt = useRef(0);

  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    request<T>(path, controller.signal)
      .then((data) => {
        loadedAt.current = Date.now();
        setState({ path, data, error: null });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const known = error instanceof ApiError ? error : new ApiError("Unexpected error.", 0);
        setState({ path, data: null, error: known });
      })
      .finally(() => {
        if (!controller.signal.aborted) setSettled(attempt);
      });
    return () => controller.abort();
  }, [path, attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    if (!refreshMs) return;
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      // A phone can reopen the app hours later. Don't show that old answer while refreshing.
      if (Date.now() - loadedAt.current > 2 * refreshMs) {
        setState({ path: null, data: null, error: null });
      }
      reload();
    };
    const timer = setInterval(tick, refreshMs);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [refreshMs, reload]);

  const current = state.path === path;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: path !== null && (!current || settled !== attempt),
    reload,
  };
}
