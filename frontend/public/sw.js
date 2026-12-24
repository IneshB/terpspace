// Shows notifications and nothing else. It has no fetch handler and saves no pages, because a
// saved copy could show old availability as if it were current.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data.json();
  } catch {
    // Browsers require every push to show something.
  }
  event.waitUntil(
    self.registration.showNotification(message.title || "A favorite room may be free", {
      body: message.body || "Open TerpSpace to check the schedule.",
      icon: "/icon-192.png",
      tag: "favorites",
      renotify: true,
      data: { url: message.url || "/favorites" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data.url, self.location.origin);
  // Only ever open this site.
  const target = url.origin === self.location.origin ? url.href : self.location.origin;
  event.waitUntil(self.clients.openWindow(target));
});
