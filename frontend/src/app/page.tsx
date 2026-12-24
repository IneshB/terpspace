import { Suspense } from "react";
import { Finder, Skeleton } from "@/components/finder";

export default function Home() {
  return (
    <Suspense
      fallback={
        <>
          <h1 className="mb-4 text-2xl font-bold">Study spaces available now</h1>
          <Skeleton />
        </>
      }
    >
      <Finder />
    </Suspense>
  );
}
