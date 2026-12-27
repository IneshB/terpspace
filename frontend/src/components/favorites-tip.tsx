"use client";

import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { inMobileSafari, isInstalled } from "@/lib/device";

const KEY = "terpspace.favorites-tip";
const STARRED = "terpspace:starred";

/** Call when a room is added to favorites. */
export const announceStar = () => window.dispatchEvent(new Event(STARRED));

/**
 * Safari deletes a site's storage after 7 days of use without a visit to it. Home screen apps are
 * exempt but keep their own storage, so favorites have to be added again there.
 */
export function FavoritesTip() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const starred = () => {
      if (!inMobileSafari() || isInstalled()) return;
      try {
        if (localStorage.getItem(KEY)) return;
        localStorage.setItem(KEY, "shown");
      } catch {
        // Storage is blocked, so favorites won't last here either way.
      }
      setOpen(true);
    };
    window.addEventListener(STARRED, starred);
    return () => window.removeEventListener(STARRED, starred);
  }, []);

  return (
    <div
      role="status"
      className="pointer-events-none fixed inset-x-0 bottom-0 z-10 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
    >
      {open && (
        <div className="pointer-events-auto mx-auto flex max-w-md items-start rounded-2xl bg-free-soft pl-4 text-sm text-free-ink shadow-lg">
          <p className="flex-1 py-3">
            <strong>Want to keep your favorites?</strong> Safari can erase them if you don&apos;t
            visit for a week. Tap Share, then Add to Home Screen, and star your rooms again there.
          </p>
          <button
            type="button"
            aria-label="Close this tip"
            className="grid size-11 shrink-0 place-items-center"
            onClick={() => setOpen(false)}
          >
            <X aria-hidden="true" className="size-4" />
          </button>
        </div>
      )}
    </div>
  );
}
