import type { Metadata } from "next";
import { Suspense } from "react";
import { Band } from "@/components/chrome";
import { MapView } from "@/components/map-view";

export const metadata: Metadata = { title: "Campus map" };

export default function Page() {
  return (
    <Suspense
      fallback={
        <Band>
          <h1 className="text-3xl leading-tight font-bold sm:text-4xl">Campus map</h1>
        </Band>
      }
    >
      <MapView />
    </Suspense>
  );
}
