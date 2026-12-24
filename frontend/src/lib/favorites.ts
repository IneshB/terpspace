import { useSyncExternalStore } from "react";

const KEY = "terpspace.favorites";
export const MAX_FAVORITES = 30;
const NONE: string[] = [];
let known: string[] | null = null;
const listeners = new Set<() => void>();

export function parseFavorites(text: string | null): string[] {
  try {
    const value: unknown = JSON.parse(text ?? "[]");
    if (!Array.isArray(value)) return [];
    const rooms = value.filter(
      (v): v is string => typeof v === "string" && /^[\w-]{1,40}$/.test(v),
    );
    return [...new Set(rooms)].slice(0, MAX_FAVORITES);
  } catch {
    return [];
  }
}

function read(): string[] {
  if (!known) {
    try {
      known = parseFavorites(localStorage.getItem(KEY));
    } catch {
      known = [];
    }
  }
  return known;
}

function subscribe(listener: () => void) {
  // Another tab changed them.
  const changed = (event: StorageEvent) => {
    if (event.key !== KEY && event.key !== null) return;
    known = null;
    listener();
  };
  listeners.add(listener);
  window.addEventListener("storage", changed);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", changed);
  };
}

/** Room IDs saved in this browser, newest last. */
export function useFavorites(): string[] {
  return useSyncExternalStore(subscribe, read, () => NONE);
}

/** Returns false when the list is full. */
export function toggleFavorite(roomId: string): boolean {
  const now = read();
  const has = now.includes(roomId);
  if (!has && now.length >= MAX_FAVORITES) return false;
  known = has ? now.filter((id) => id !== roomId) : [...now, roomId];
  try {
    localStorage.setItem(KEY, JSON.stringify(known));
  } catch {
    // Storage is blocked, so favorites last until the page closes.
  }
  listeners.forEach((listener) => listener());
  return true;
}
