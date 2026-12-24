import Link from "next/link";
import { Body } from "@/components/chrome";

export default function NotFound() {
  return (
    <Body>
      <h1 className="text-2xl font-bold">That page doesn&apos;t exist</h1>
      <Link href="/" className="button mt-4">
        Find a room
      </Link>
    </Body>
  );
}
