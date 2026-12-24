"use client";

import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";
import type { MapBuilding } from "@/lib/rooms";

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CAMPUS: L.LatLngTuple = [38.987, -76.943];

function pin(building: MapBuilding, selected: boolean) {
  const look = selected
    ? "map-pin map-pin-on"
    : building.free.length
      ? "map-pin"
      : "map-pin map-pin-none";
  // Only a number goes into this HTML.
  return L.divIcon({
    className: "map-anchor",
    html: `<span class="${look}">${Number(building.free.length)}</span>`,
    iconSize: [44, 44],
  });
}

export default function CampusMap({
  buildings,
  selected,
  onSelect,
}: {
  buildings: MapBuilding[];
  selected: string | null;
  onSelect: (code: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const pins = useRef(new Map<string, L.Marker>());

  useEffect(() => {
    const created = L.map(box.current!, { minZoom: 14, maxZoom: 19 }).setView(CAMPUS, 16);
    L.tileLayer(TILES, {
      maxZoom: 19,
      // The tile service needs to see which site is asking. The rest of the site sends nothing.
      referrerPolicy: "strict-origin-when-cross-origin",
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, <a href="https://www.openstreetmap.org/fixthemap">report a map issue</a>',
    }).addTo(created);
    map.current = created;
    const markers = pins.current;
    return () => {
      created.remove();
      map.current = null;
      markers.clear();
    };
  }, []);

  useEffect(() => {
    if (!map.current) return;
    for (const building of buildings) {
      const count = building.free.length;
      const on = building.code === selected;
      // Pins are kept and updated, so keyboard focus stays where it is.
      let marker = pins.current.get(building.code);
      if (!marker) {
        marker = L.marker([building.latitude, building.longitude], { icon: pin(building, on) })
          .on("click", () => onSelect(building.code))
          // Leaflet gives pins the button role, but not the keys that go with it.
          .on("keydown", ({ originalEvent: event }: L.LeafletKeyboardEvent) => {
            if (event.key !== "Enter" && event.key !== " ") return;
            event.preventDefault();
            onSelect(building.code);
          })
          .addTo(map.current);
        pins.current.set(building.code, marker);
      }
      marker.setIcon(pin(building, on)).setZIndexOffset(on ? 1000 : count);
      const label = `${building.name}: ${count} ${count === 1 ? "room" : "rooms"} free`;
      marker.getElement()?.setAttribute("aria-label", label);
      marker.getElement()?.setAttribute("title", label);
    }
  }, [buildings, selected, onSelect]);

  useEffect(() => {
    const building = buildings.find((b) => b.code === selected);
    if (building) map.current?.panTo([building.latitude, building.longitude]);
    // Only a new choice moves the map, not a refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  return (
    <div
      ref={box}
      role="region"
      aria-label="Campus map"
      className="isolate h-[45svh] min-h-72 rounded-2xl shadow-xs lg:h-[70svh]"
    />
  );
}
