// Mirrors backend/app/api/schemas.py.
export type Status =
  | "scheduled_occupied"
  | "scheduled_free"
  | "unknown_schedule"
  | "outside_hours"
  | "building_access_unknown"
  | "possibly_available_unverified";

export type Access =
  "within_building_hours" | "within_general_hours" | "outside_published_hours" | "unknown";

export interface PushInfo {
  public_key: string | null;
}

/** What the stored room bookings cover. */
export interface Bookings {
  read_at: string;
  covers_from: string;
  covers_to: string;
  rooms: number;
  includes_date: boolean;
}

export interface Notice {
  code: "demo_data" | "stale_data" | "special_date" | "outside_hours" | "unassigned_classes";
  message: string;
}

export interface Metadata {
  queried_at: string;
  term: { id: string; name: string; starts_on: string; ends_on: string };
  data: { is_demo: boolean; is_stale: boolean; data_as_of: string; provider: string };
  calendar: {
    date: string;
    kind: string;
    timetable_applies: boolean;
    message: string | null;
    next_class_day: string | null;
  };
  bookings: Bookings | null;
  eligible_rooms: number;
  warnings: Notice[];
}

export interface Building {
  code: string;
  name: string;
  latitude: number | null;
  longitude: number | null;
}

export interface Room {
  id: string;
  number: string;
  building: Building;
  room_type: string | null;
  capacity: number | null;
  features: string[] | null;
  /** A guess that students may not be able to use the room. Null doesn't mean it is open. */
  doubt: "mostly_labs" | "few_classes" | "one_department" | null;
}

export interface RoomAvailability {
  room: Room;
  at: string;
  status: Status;
  occupied_by: "class" | "booking" | null;
  access: Access;
  interval_start: string;
  interval_end: string;
  available_minutes: number;
  ends_because: "class" | "booking" | "closing" | "end_of_day" | null;
  next_class_start: string | null;
  next_free_start: string | null;
  next_free_end: string | null;
}

export interface AvailabilityList {
  meta: Metadata;
  at: string;
  total: number;
  results: RoomAvailability[];
}

export interface BuildingList {
  results: (Building & { room_count: number })[];
}

export interface BuildingDetail extends Building {
  room_count: number;
  rooms: Room[];
}

export interface ScheduledClass {
  weekday: number;
  starts_at: string;
  ends_at: string;
  course: string;
  title: string | null;
  kind: string;
  section_count: number;
  starts_on: string;
  ends_on: string;
}

export interface RoomDetail {
  meta: Metadata;
  room: Room;
  now: RoomAvailability;
  week: ScheduledClass[];
  hours: {
    weekday: number;
    opens: string | null;
    closes: string | null;
    building_specific: boolean;
    source_url: string;
  }[];
}

/** Self-reported check-ins. A room missing from counts has none. */
export interface Presence {
  queried_at: string;
  counted_at: string;
  counts: Record<string, number>;
  mine: { room_id: string; room_name: string; expires_at: string } | null;
}

export interface Segment {
  start: string;
  end: string;
  status: Status;
  occupied_by: "class" | "booking" | null;
}

export interface Timeline {
  bookings_checked: boolean;
  meta: Metadata;
  room: Room;
  date: string;
  segments: Segment[];
  classes: ScheduledClass[];
}
