import Link from "next/link";
import { CampusClock } from "./clock";
import { Nav } from "./nav";
import { PresenceBar } from "./presence";

function Mark() {
  return (
    <svg viewBox="0 0 18 16" className="h-5" aria-hidden="true">
      <path d="M0 0h18v4H0z" fill="#fff" />
      <path d="M0 6h7v10H0z" fill="#fff" opacity=".4" />
      <path d="M9 6h9v10H9z" fill="#5fe0b5" />
    </svg>
  );
}

export function Header() {
  return (
    <header className="bg-band text-band-ink">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 pt-2">
        <Link href="/" className="flex min-h-11 items-center gap-2.5 rounded text-lg font-bold">
          <Mark />
          TerpSpace
        </Link>
        <CampusClock />
      </div>
      <Nav />
      <PresenceBar />
    </header>
  );
}

/** The coloured top of a page. It continues the header. */
export function Band({ children }: { children: React.ReactNode }) {
  return (
    <div className="bg-band text-band-ink">
      <div className="mx-auto max-w-5xl px-4 pt-3 pb-5 sm:pt-6 sm:pb-8">{children}</div>
    </div>
  );
}

export function Body({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-5xl px-4 pt-4 sm:pt-6">{children}</div>;
}

export function Footer() {
  return (
    <footer className="mx-auto mt-12 max-w-5xl px-4 pb-8 text-sm text-muted">
      <div className="max-w-[75ch] space-y-2 border-t border-line pt-5">
        <p>
          Scheduled free means no class is listed. Exams, closures and some bookings aren&apos;t
          included, and no clear university rule on studying in empty classrooms was found. If a
          room is locked or needed, please find another.
        </p>
        <p>
          TerpSpace is an independent student project. It isn&apos;t affiliated with or endorsed by
          the University of Maryland. Schedules come from{" "}
          <a className="underline" href="https://beta.umd.io/">
            umd.io
          </a>{" "}
          and the{" "}
          <a className="underline" href="https://registrar.umd.edu/">
            Office of the Registrar
          </a>
          . Searches are counted in daily totals, never by person.
        </p>
      </div>
    </footer>
  );
}
