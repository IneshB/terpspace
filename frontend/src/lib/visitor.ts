const KEY = "terpspace.visitor";
let fallback: string | null = null;

/** The random ID behind a check-in, if this browser has made one. */
export function visitorId(): string | null {
  try {
    return localStorage.getItem(KEY) ?? fallback;
  } catch {
    return fallback;
  }
}

/** Made on the first check-in, so people who only browse never get an ID. */
export function ensureVisitorId(): string {
  const known = visitorId();
  if (known && /^[0-9a-f]{32}$/.test(known)) return known;
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const id = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  fallback = id;
  try {
    localStorage.setItem(KEY, id);
  } catch {
    // Storage is blocked. The ID then lasts until the page closes.
  }
  return id;
}
