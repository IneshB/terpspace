"use client";

import { Star } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/api";
import { MAX_FAVORITES, toggleFavorite, useFavorites } from "@/lib/favorites";
import { sync } from "@/lib/push";
import type { AvailabilityList } from "@/lib/types";
import { count } from "@/lib/usage";
import { Band, Body } from "./chrome";
import { announceStar } from "./favorites-tip";
import { NotificationPanel } from "./notifications";
import { RoomCard } from "./room-card";
import { ErrorPanel, Notices } from "./ui";

export function FavoriteButton({ roomId, label }: { roomId: string; label?: boolean }) {
  const saved = useFavorites().includes(roomId);
  const [full, setFull] = useState(false);
  const name = roomId.replace("-", " ");
  return (
    <>
      <button
        type="button"
        aria-pressed={saved}
        aria-label={`Favorite ${name}`}
        className={
          label
            ? "inline-flex min-h-11 items-center gap-2 rounded-lg bg-white/15 px-3 text-sm font-semibold"
            : "relative z-1 -mt-1.5 -mr-2.5 grid size-11 shrink-0 place-items-center rounded-lg"
        }
        onClick={() => {
          const done = toggleFavorite(roomId);
          setFull(!done);
          if (done && !saved) {
            announceStar();
            count({ favorite: roomId });
          }
        }}
      >
        <Star
          aria-hidden="true"
          className={`size-5 ${saved ? "fill-star text-star" : label ? "" : "text-muted"}`}
        />
        {label && "Favorite"}
      </button>
      {full && (
        <span role="alert" className="sr-only">
          You can save up to {MAX_FAVORITES} rooms.
        </span>
      )}
    </>
  );
}

/** Tells the server when the rooms behind this browser's notifications change. */
export function PushSync() {
  const rooms = useFavorites();
  useEffect(() => {
    // Wait a moment, so tapping several stars sends one update.
    const timer = setTimeout(() => void sync(rooms).catch(() => {}), 1500);
    return () => clearTimeout(timer);
  }, [rooms]);
  return null;
}

export function FavoritesView() {
  const favorites = useFavorites();
  const rooms = useApi<AvailabilityList>(
    favorites.length ? "/free-now?limit=1000&include_occupied=true" : null,
    60_000,
  );
  const found = new Map(rooms.data?.results.map((r) => [r.room.id, r]));
  // Free rooms first, then those free later, then the rest.
  const rank = (id: string) => {
    const item = found.get(id);
    return !item ? 2 : item.status === "scheduled_free" ? 0 : 1;
  };
  const ordered = [...favorites].sort((a, b) => rank(a) - rank(b));
  const meta = rooms.data?.meta;

  return (
    <>
      <Band>
        <h1 className="text-3xl leading-tight font-bold sm:text-4xl">Favorite rooms</h1>
        <p className="mt-1 text-band-muted sm:text-lg">Saved in this browser.</p>
      </Band>
      <Body>
        <div className="space-y-4">
          <NotificationPanel rooms={favorites} />
          {favorites.length === 0 && (
            <div className="rounded-2xl bg-panel p-6 shadow-xs">
              <h2 className="text-lg font-semibold">No favorites yet</h2>
              <p className="mt-1 max-w-[60ch] text-muted">
                Tap the star on any room to keep it here.
              </p>
              <Link href="/" className="button button-main mt-4">
                Find a room
              </Link>
            </div>
          )}
          {meta && <Notices items={meta.warnings.filter((w) => w.code !== "unassigned_classes")} />}
          {rooms.error && <ErrorPanel message={rooms.error.message} onRetry={rooms.reload} />}
          {ordered.length > 0 && !rooms.error && (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {ordered.map((id) => {
                const item = found.get(id);
                if (item) {
                  return (
                    <RoomCard key={id} item={{ ...item, distance: null }} linkQuery="" showPeople />
                  );
                }
                return (
                  <li key={id} className="relative rounded-2xl bg-panel p-4 shadow-xs">
                    <div className="flex items-start justify-between gap-3">
                      <h2 className="signage text-2xl leading-8">
                        <Link
                          href={`/rooms/${id}`}
                          className="after:absolute after:inset-0 after:rounded-2xl"
                        >
                          {id.replace("-", " ")}
                        </Link>
                      </h2>
                      <FavoriteButton roomId={id} />
                    </div>
                    <p className="mt-2 text-[0.9375rem] font-semibold">
                      {!meta
                        ? "Checking the class schedule…"
                        : meta.calendar.timetable_applies
                          ? "Not scheduled free again today"
                          : "No answer for today"}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </Body>
    </>
  );
}
