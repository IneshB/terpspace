import Link from "next/link";
import { CampusClock } from "./clock";

function Mark() {
  return (
    <svg viewBox="0 0 32 32" className="size-8" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="#b3121d" />
      <path d="M7 9h18v4H7z" fill="#fff" />
      <path d="M7 15h7v9H7z" fill="#fff" opacity=".45" />
      <path d="M16 15h9v9h-9z" fill="#ffd200" />
    </svg>
  );
}

export function Header() {
  return (
    <header className="border-b border-line bg-panel">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-2.5">
        <Link href="/" className="flex items-center gap-2.5 rounded text-xl font-bold">
          <Mark />
          TerpSpace
        </Link>
        <CampusClock />
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="mx-auto mt-12 max-w-5xl border-t border-line px-4 py-6 text-sm text-muted">
      <div className="max-w-[70ch] space-y-3">
        <p>
          <strong className="text-ink">Scheduled free means no class is listed.</strong> Schedules
          leave out exams, club meetings, reserved events, maintenance and closures. If a room is
          locked or in use, please find another one.
        </p>
        <p>
          We haven&apos;t found a clear university rule on studying in empty classrooms, so treat
          that as unverified and leave if staff or a class need the room.
        </p>
        <p>
          TerpSpace is an independent student project. It isn&apos;t affiliated with or endorsed by
          the University of Maryland. Schedule data comes from{" "}
          <a className="underline" href="https://beta.umd.io/">
            umd.io
          </a>{" "}
          and the{" "}
          <a className="underline" href="https://registrar.umd.edu/">
            Office of the Registrar
          </a>
          .
        </p>
      </div>
    </footer>
  );
}
