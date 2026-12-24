import { request } from "./api";
import type { PushInfo } from "./types";

const SYNCED = "terpspace.push-synced";
const LENGTH = "terpspace.push-minutes";
export const LENGTHS = [30, 45, 60, 90, 120];
let length: number | null = null;

/** The shortest free time this person wants to hear about, in minutes. */
export function alertLength(): number {
  if (length === null) {
    try {
      const stored = Number(localStorage.getItem(LENGTH));
      length = LENGTHS.includes(stored) ? stored : 45;
    } catch {
      length = 45;
    }
  }
  return length;
}

export function setAlertLength(minutes: number) {
  length = minutes;
  try {
    localStorage.setItem(LENGTH, String(minutes));
  } catch {
    // Storage is blocked, so the choice lasts until the page closes.
  }
}

const signal = () => AbortSignal.timeout(12_000);
const json = { "Content-Type": "application/json" };

export const pushSupported = () =>
  "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported() || Notification.permission !== "granted") return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  return (await registration?.pushManager.getSubscription()) ?? null;
}

async function save(subscription: PushSubscription, rooms: string[]) {
  const { endpoint, keys } = subscription.toJSON();
  await request("/push-subscription", signal(), {
    method: "PUT",
    headers: json,
    body: JSON.stringify({ endpoint, keys, rooms, min_minutes: alertLength() }),
  });
  remember(rooms);
}

const stamp = (rooms: string[]) => `${new Date().toDateString()} ${alertLength()} ${rooms.join()}`;
function remember(rooms: string[]) {
  try {
    localStorage.setItem(SYNCED, stamp(rooms));
  } catch {
    // It will be sent again next time, which does no harm.
  }
}

/** Ask for permission and sign up. Must be called from a tap. */
export async function turnOn(rooms: string[]): Promise<"on" | "denied"> {
  if ((await Notification.requestPermission()) !== "granted") return "denied";
  const { public_key } = await request<PushInfo>("/push", signal());
  if (!public_key) throw new Error("Notifications aren't set up");
  await navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" });
  const registration = await navigator.serviceWorker.ready;
  // One made with an older key would never receive anything.
  await (await registration.pushManager.getSubscription())?.unsubscribe();
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: public_key,
  });
  try {
    await save(subscription, rooms);
  } catch (cause) {
    await subscription.unsubscribe();
    throw cause;
  }
  return "on";
}

export async function turnOff() {
  const subscription = await currentSubscription();
  if (!subscription) return;
  const { endpoint } = subscription;
  // The browser stops first, so alerts end even if the server can't be reached.
  await subscription.unsubscribe();
  await request("/push-subscription", signal(), {
    method: "DELETE",
    headers: json,
    body: JSON.stringify({ endpoint }),
  }).catch(() => {
    // The server forgets it on the next failed alert.
  });
}

/** Keep the server's list of rooms current, and show once a day that this browser is still used. */
export async function sync(rooms: string[]) {
  const subscription = await currentSubscription();
  if (!subscription) return;
  try {
    if (localStorage.getItem(SYNCED) === stamp(rooms)) return;
  } catch {
    // Send it.
  }
  await save(subscription, rooms);
}
