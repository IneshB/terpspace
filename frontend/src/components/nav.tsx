"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

const PAGES = [
  ["/", "Rooms"],
  ["/map", "Map"],
  ["/favorites", "Favorites"],
] as const;

/** The address of a room page is only known in the browser, so the links come first without it. */
export function Nav() {
  return (
    <Suspense fallback={<Links path={null} />}>
      <CurrentLinks />
    </Suspense>
  );
}

const CurrentLinks = () => <Links path={usePathname()} />;

function Links({ path }: { path: string | null }) {
  return (
    <nav aria-label="Main" className="mx-auto flex max-w-5xl gap-1 px-2">
      {PAGES.map(([href, name]) => {
        const here = path === href;
        return (
          <Link
            key={href}
            href={href}
            aria-current={here ? "page" : undefined}
            className={`inline-flex min-h-11 items-center border-b-2 px-2 text-[0.9375rem] font-semibold ${
              here ? "border-band-ink" : "border-transparent text-band-muted"
            }`}
          >
            {name}
          </Link>
        );
      })}
    </nav>
  );
}
