import type { Metadata } from "next";
import { Suspense } from "react";
import { RoomView } from "@/components/room-view";

type Props = PageProps<"/rooms/[roomId]">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { roomId } = await params;
  return { title: decodeURIComponent(roomId).toUpperCase().replace("-", " ") };
}

async function Room({ params }: Pick<Props, "params">) {
  const { roomId } = await params;
  const id = decodeURIComponent(roomId).toUpperCase();
  return <RoomView key={id} roomId={id} />;
}

export default function RoomPage({ params }: Props) {
  return (
    <Suspense fallback={<p role="status">Loading this room&apos;s schedule…</p>}>
      <Room params={params} />
    </Suspense>
  );
}
