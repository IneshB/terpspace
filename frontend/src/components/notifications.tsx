"use client";

import { Bell } from "lucide-react";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/api";
import { isInstalled, phoneKind } from "@/lib/device";
import {
  alertLength,
  currentSubscription,
  LENGTHS,
  pushSupported,
  setAlertLength,
  sync,
  turnOff,
  turnOn,
} from "@/lib/push";
import { formatDuration } from "@/lib/time";
import type { PushInfo } from "@/lib/types";

type State = "checking" | "needs-app" | "unsupported" | "off" | "on" | "denied";

async function look(): Promise<State> {
  if (!pushSupported()) {
    return phoneKind() === "apple" && !isInstalled() ? "needs-app" : "unsupported";
  }
  if (Notification.permission === "denied") return "denied";
  return (await currentSubscription()) ? "on" : "off";
}

const TEXT: Record<Exclude<State, "checking">, string> = {
  "needs-app":
    "Add TerpSpace to your home screen, open it from there, then turn on notifications here. In your browser, tap Share, then Add to Home Screen.",
  unsupported: "This browser can't show notifications.",
  off: "Get a notification shortly before a class ends in a favorite room and leaves it scheduled free.",
  on: "You'll hear shortly before a favorite room is scheduled free. Alerts use the class schedule, so check the door.",
  denied: "Notifications are blocked. Allow them for TerpSpace in your device or browser settings.",
};

export function NotificationPanel({ rooms }: { rooms: string[] }) {
  const info = useApi<PushInfo>("/push");
  const [state, setState] = useState<State>("checking");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [length, setLength] = useState(45);

  useEffect(() => {
    let here = true;
    look()
      .catch((): State => "unsupported")
      .then((result) => {
        if (!here) return;
        setLength(alertLength());
        setState(result);
      });
    return () => {
      here = false;
    };
  }, []);

  if (!info.data?.public_key || state === "checking") return null;

  async function change(action: () => Promise<State>) {
    setBusy(true);
    setFailed(false);
    try {
      setState(await action());
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  return (
    <section
      aria-labelledby="notifications"
      className="rounded-2xl bg-panel p-4 shadow-xs sm:flex sm:items-center sm:justify-between sm:gap-6 sm:p-5"
    >
      <div>
        <h2 id="notifications" className="flex items-center gap-2 text-lg font-bold">
          <Bell aria-hidden="true" className="size-5" />
          {state === "on" ? "Notifications are on" : "Notifications"}
        </h2>
        <p aria-live="polite" className="mt-0.5 max-w-[60ch] text-sm text-muted">
          {TEXT[state]}
          {(state === "on" || state === "off") &&
            " TerpSpace keeps your list of favorites and this browser's notification address until you turn them off."}
        </p>
        {(state === "on" || state === "off") && (
          <label className="mt-2 flex flex-wrap items-center gap-2 text-sm font-medium">
            Only if free for at least
            <select
              className="field w-auto"
              value={length}
              disabled={busy}
              onChange={(e) => {
                const minutes = Number(e.target.value);
                setLength(minutes);
                setAlertLength(minutes);
                if (state === "on") void change(async () => (await sync(rooms), "on"));
              }}
            >
              {LENGTHS.map((minutes) => (
                <option key={minutes} value={minutes}>
                  {formatDuration(minutes)}
                </option>
              ))}
            </select>
          </label>
        )}
        {failed && (
          <p role="alert" className="mt-1 text-sm font-medium text-alert">
            That didn&apos;t work. Try again.
          </p>
        )}
      </div>
      {state === "off" && (
        <button
          type="button"
          className="button button-main mt-3 w-full shrink-0 sm:mt-0 sm:w-auto"
          disabled={busy || rooms.length === 0}
          onClick={() => void change(() => turnOn(rooms))}
        >
          {rooms.length ? "Turn on" : "Add a favorite first"}
        </button>
      )}
      {state === "on" && (
        <button
          type="button"
          className="button mt-3 w-full shrink-0 sm:mt-0 sm:w-auto"
          disabled={busy}
          onClick={() => void change(async () => (await turnOff(), "off"))}
        >
          Turn off
        </button>
      )}
    </section>
  );
}
