import { Suspense } from "react";
import { Band, Body } from "@/components/chrome";
import { Finder, Skeleton } from "@/components/finder";

export default function Home() {
  return (
    <Suspense
      fallback={
        <>
          <Band>
            <h1 className="text-3xl font-bold">Study spaces available now</h1>
          </Band>
          <Body>
            <Skeleton />
          </Body>
        </>
      }
    >
      <Finder />
    </Suspense>
  );
}
