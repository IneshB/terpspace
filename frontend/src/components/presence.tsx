"use client";

import { MapPin, Users } from "lucide-react";
import Link from "next/link";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, request } from "@/lib/api";
import { formatTime } from "@/lib/time";
import type { Presence, RoomAvailability } from "@/lib/types";
import { ensureVisitorId, visitorId } from "@/lib/visitor";

const REFRESH_MS = 30_000;

interface PresenceState {
  /** Null until known, or when it can't be loaded. Never shown as zero. */
  presence: Presence | null;
  busy: boolean;
  error: string | null;
  enter: (roomId: string) => void;
  leave: () => void;
}

const Context = createContext<PresenceState | null>(null);

function usePresence(): PresenceState {
  const state = useContext(Context);
  if (!state) throw new Error("usePresence needs a PresenceProvider");
  return state;
}

export function PresenceProvider({ children }: { children: ReactNode }) {
  const [presence, setPresence] = useState<Presence | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Only the newest request may update the page, so a slow refresh can't undo a check-in.
  const latest = useRef<AbortController | null>(null);
  const loadedAt = useRef(0);

  const send = useCallback(async (path: string, visitor: string | null, init?: RequestInit) => {
    latest.current?.abort();
    const controller = new AbortController();
    latest.current = controller;
    const headers: Record<string, string> = visitor ? { "X-Visitor-Id": visitor } : {};
    if (init?.body) headers["Content-Type"] = "application/json";
    try {
      setPresence(await request<Presence>(path, controller.signal, { ...init, headers }));
      loadedAt.current = Date.now();
      setError(null);
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (init) {
        setError(cause instanceof ApiError ? cause.message : "That didn't work. Try again.");
      } else {
        setPresence(null);
      }
    }
  }, []);

  const changing = useRef(false);
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible" && !changing.current) {
        // Drop counts from before the app was put away, as they are no longer current.
        if (Date.now() - loadedAt.current > 2 * REFRESH_MS) setPresence(null);
        void send("/presence", visitorId());
      }
    };
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      latest.current?.abort();
    };
  }, [send]);

  const change = useCallback(
    async (init: RequestInit) => {
      if (changing.current) return;
      changing.current = true;
      setBusy(true);
      await send("/check-in", ensureVisitorId(), init);
      changing.current = false;
      setBusy(false);
    },
    [send],
  );

  const value = useMemo(
    () => ({
      presence,
      busy,
      error,
      enter: (roomId: string) =>
        void change({ method: "PUT", body: JSON.stringify({ room_id: roomId }) }),
      leave: () => void change({ method: "DELETE" }),
    }),
    [presence, busy, error, change],
  );
  return <Context value={value}>{children}</Context>;
}

/** Shown on every page while you are checked in. */
export function PresenceBar() {
  const { presence, busy, leave } = usePresence();
  const mine = presence?.mine;
  if (!mine) return null;
  return (
    <section aria-label="Your check-in" className="mt-1 bg-people text-people-ink">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-1 text-sm">
        <p className="flex items-center gap-2">
          <MapPin aria-hidden="true" className="size-4 shrink-0" />
          <span>
            You&apos;re in{" "}
            <Link href={`/rooms/${mine.room_id}`} className="font-bold underline">
              {mine.room_name}
            </Link>{" "}
            until {formatTime(mine.expires_at)}
          </span>
        </p>
        <button
          type="button"
          disabled={busy}
          onClick={leave}
          className="min-h-11 rounded px-2 font-bold underline outline-people-ink!"
        >
          Leave
        </button>
      </div>
    </section>
  );
}

/** How many students say they are in a room. */
export function HeadCount({ roomId }: { roomId: string }) {
  const { presence } = usePresence();
  if (!presence) return null;
  const count = presence.counts[roomId] ?? 0;
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full py-1 text-sm font-semibold ${
        count ? "bg-people px-2.5 text-people-ink" : "text-muted"
      }`}
    >
      <Users aria-hidden="true" className="size-4" />
      {count} here
    </span>
  );
}

export function CheckInPanel({ now }: { now: RoomAvailability }) {
  const { presence, busy, error, enter, leave } = usePresence();
  const free = now.status === "scheduled_free";
  const count = presence?.counts[now.room.id] ?? 0;
  const mine = presence?.mine;
  const here = mine?.room_id === now.room.id;

  return (
    <section
      aria-labelledby="check-in"
      className="rounded-2xl bg-panel p-4 shadow-xs sm:flex sm:items-center sm:justify-between sm:gap-6 sm:p-5"
    >
      <div>
        <h2 id="check-in" aria-live="polite" className="text-xl font-bold">
          {!presence
            ? "Student count unavailable"
            : count === 0
              ? "No students checked in"
              : `${count} ${count === 1 ? "student" : "students"} here`}
        </h2>
        <p className="mt-0.5 max-w-[60ch] text-sm text-muted">
          {free
            ? "Students add themselves, so there may be more people inside. No name or account needed."
            : "You can check in while a room is scheduled free."}
        </p>
        {error && (
          <p role="alert" className="mt-1 text-sm font-medium text-alert">
            {error}
          </p>
        )}
      </div>
      {here ? (
        <button
          type="button"
          className="button mt-3 w-full shrink-0 sm:mt-0 sm:w-auto"
          disabled={busy}
          onClick={leave}
        >
          Leave this room
        </button>
      ) : (
        free && (
          <button
            type="button"
            className="button button-main mt-3 w-full shrink-0 sm:mt-0 sm:w-auto"
            disabled={busy}
            onClick={() => enter(now.room.id)}
          >
            {mine ? `Move here from ${mine.room_name}` : "I'm in this room"}
          </button>
        )
      )}
    </section>
  );
}
