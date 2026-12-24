import Link from "next/link";

export default function NotFound() {
  return (
    <>
      <h1 className="text-2xl font-bold">That page doesn&apos;t exist</h1>
      <Link href="/" className="button mt-4">
        Find a room
      </Link>
    </>
  );
}
