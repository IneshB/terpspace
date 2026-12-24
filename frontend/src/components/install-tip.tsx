"use client";

import { Smartphone, X } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";

const KEY = "terpspace.install-tip";

/** Chrome's event for offering an install. Not in TypeScript's DOM types. */
interface InstallPromptEvent extends Event {
  prompt: () => Promise<unknown>;
}

type Phone = "apple" | "android" | null;

function phone(): Phone {
  const installed =
    window.matchMedia("(display-mode: standalone)").matches ||
    ("standalone" in navigator && navigator.standalone === true);
  if (installed) return null;
  try {
    if (localStorage.getItem(KEY)) return null;
  } catch {
    // Storage is blocked, so the tip can only be closed for this visit.
  }
  const agent = navigator.userAgent;
  if (/Android/.test(agent)) return "android";
  // iPads describe themselves as Macs, but Macs have no touch screen.
  const pad = /Macintosh/.test(agent) && navigator.maxTouchPoints > 1;
  return pad || /iPhone|iPad|iPod/.test(agent) ? "apple" : null;
}

const never = () => () => {};

/** Phones only: how to add TerpSpace to the home screen. */
export function InstallTip() {
  const kind = useSyncExternalStore<Phone>(never, phone, () => null);
  const [closed, setClosed] = useState(false);
  const [open, setOpen] = useState(false);
  const [offer, setOffer] = useState<InstallPromptEvent | null>(null);

  useEffect(() => {
    const offered = (event: Event) => {
      event.preventDefault();
      setOffer(event as InstallPromptEvent);
    };
    const installed = () => setClosed(true);
    window.addEventListener("beforeinstallprompt", offered);
    window.addEventListener("appinstalled", installed);
    return () => {
      window.removeEventListener("beforeinstallprompt", offered);
      window.removeEventListener("appinstalled", installed);
    };
  }, []);

  if (!kind || closed) return null;

  function close() {
    setClosed(true);
    try {
      localStorage.setItem(KEY, "closed");
    } catch {
      // It will show again next time.
    }
  }

  function add() {
    if (!offer) return setOpen((was) => !was);
    // Chrome allows each offer to be used once. After that, show the steps.
    void offer.prompt().catch(() => setOpen(true));
    setOffer(null);
  }

  return (
    <section
      aria-label="Add to home screen"
      className="mb-3 rounded-2xl bg-free-soft pl-4 text-sm text-free-ink"
    >
      <div className="flex items-center gap-2">
        <Smartphone aria-hidden="true" className="size-4 shrink-0" />
        <p className="flex-1 py-2 font-medium">Use TerpSpace like an app</p>
        <button
          type="button"
          aria-expanded={offer ? undefined : open}
          className="min-h-11 px-1 font-bold underline"
          onClick={add}
        >
          {offer ? "Install" : open ? "Hide steps" : "Show how"}
        </button>
        <button
          type="button"
          aria-label="Close this tip"
          className="grid size-11 shrink-0 place-items-center"
          onClick={close}
        >
          <X aria-hidden="true" className="size-4" />
        </button>
      </div>
      {open && (
        <ol className="list-decimal space-y-1 pr-4 pb-3 pl-4">
          {kind === "apple" ? (
            <>
              <li>Tap Share. In some versions it&apos;s behind the ••• button.</li>
              <li>Scroll down and tap Add to Home Screen.</li>
            </>
          ) : (
            <>
              <li>Open your browser&apos;s menu, usually ⋮.</li>
              <li>Tap Add to Home screen or Install app.</li>
            </>
          )}
        </ol>
      )}
    </section>
  );
}
