/** Opened from the home screen, not in a browser tab. */
export function isInstalled(): boolean {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    ("standalone" in navigator && navigator.standalone === true)
  );
}

export function phoneKind(): "apple" | "android" | null {
  const agent = navigator.userAgent;
  if (/Android/.test(agent)) return "android";
  // iPads describe themselves as Macs, but Macs have no touch screen.
  const pad = /Macintosh/.test(agent) && navigator.maxTouchPoints > 1;
  return pad || /iPhone|iPad|iPod/.test(agent) ? "apple" : null;
}

/** Safari on an iPhone or iPad. Other browsers there add their own name, or leave out Safari's. */
export function inMobileSafari(): boolean {
  const agent = navigator.userAgent;
  return (
    phoneKind() === "apple" &&
    /Version\/.*Safari\//.test(agent) &&
    !/CriOS|FxiOS|EdgiOS|OPiOS|OPT\/|DuckDuckGo/.test(agent)
  );
}
