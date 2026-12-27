import type { Metadata, Viewport } from "next";
import { Archivo } from "next/font/google";
import { Footer, Header } from "@/components/chrome";
import { PushSync } from "@/components/favorites";
import { FavoritesTip } from "@/components/favorites-tip";
import { PresenceProvider } from "@/components/presence";
import "./globals.css";

const archivo = Archivo({ variable: "--font-archivo", subsets: ["latin"], axes: ["wdth"] });

export const metadata: Metadata = {
  title: { default: "TerpSpace: free classrooms at UMD", template: "%s | TerpSpace" },
  description:
    "Find University of Maryland classrooms that are scheduled to be free, now or later. An independent student project.",
  appleWebApp: { capable: true, title: "TerpSpace" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#0e4a3e" },
    { media: "(prefers-color-scheme: dark)", color: "#0c3129" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${archivo.variable} h-full antialiased`}>
      <body className="min-h-full">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:rounded focus:bg-panel focus:p-3"
        >
          Skip to rooms
        </a>
        <PresenceProvider>
          <Header />
          <main id="main">{children}</main>
        </PresenceProvider>
        <PushSync />
        <FavoritesTip />
        <Footer />
      </body>
    </html>
  );
}
