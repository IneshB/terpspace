import type { MetadataRoute } from "next";

// The service worker (public/sw.js) only shows notifications. It saves no pages, because a saved
// copy could show old availability as current.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "TerpSpace",
    short_name: "TerpSpace",
    description:
      "Find University of Maryland classrooms that are scheduled to be free. An independent student project.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#f2f6f4",
    theme_color: "#0e4a3e",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
