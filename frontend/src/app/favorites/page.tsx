import type { Metadata } from "next";
import { Suspense } from "react";
import { Band } from "@/components/chrome";
import { FavoritesView } from "@/components/favorites";

export const metadata: Metadata = { title: "Favorite rooms" };

export default function Page() {
  return (
    <Suspense
      fallback={
        <Band>
          <h1 className="text-3xl leading-tight font-bold sm:text-4xl">Favorite rooms</h1>
        </Band>
      }
    >
      <FavoritesView />
    </Suspense>
  );
}
