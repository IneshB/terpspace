import type { NextConfig } from "next";

// Next.js puts small inline scripts in prerendered pages, so inline scripts stay allowed. Scripts,
// data and frames from any other address are not.
const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  // The campus map's pictures.
  "img-src 'self' data: https://tile.openstreetmap.org",
  `connect-src 'self' ${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}`.trim(),
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  {
    key: "Permissions-Policy",
    value: "geolocation=(self), camera=(), microphone=(), payment=(), usb=()",
  },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // Development needs eval and a websocket that this policy blocks.
  headers: async () =>
    process.env.NODE_ENV === "production" ? [{ source: "/(.*)", headers: securityHeaders }] : [],
  agentRules: false,
  experimental: { agentUpgrade: false },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
