export type State =
  | "accepted"
  | "picking"
  | "packed"
  | "assigned"
  | "absent"
  | "returning"
  | "returned"
  | "delivered"
  | "cancelled";
export type Order = {
  point?: Point;
  vehicle?: string;
  vehicle_slots?: number;
  grams?: number;
  total?: number;
  payment?: string;
  receipt?: {
    cents: number;
    credit: number;
    empties: { sku: string; qty: number }[];
  };
  handover?: {
    cents: number;
    matched: boolean;
    variance: number;
    empties: Record<string, number>;
    resolution?: { actor: string; at: string; reason: string };
  };
  address?: string;
  items?: {
    sku: string;
    qty: number;
    name: string;
    pack: string;
    pfand: number;
  }[];
  ref: string;
  stop: number;
  crates: number;
  due: string;
  state: State;
  version: number;
  driver?: string;
  position?: number;
  eta?: string;
  initial_eta?: string;
  ready_at?: string;
  bay?: number;
  load_start?: string;
  depart?: string;
  events: { state: State; at: string; actor?: string }[];
};
export type Board = {
  name: string;
  role: string;
  orders: Order[];
  history_before: number | null;
  stock: number | null;
};
export type Point = [number, number];
export type Overview = {
  organisation: string;
  can_manage: boolean;
  routing_mode: "approximate" | "osrm";
  positions: {
    driver: string;
    lat: number;
    lon: number;
    accuracy: number;
    received: number;
    stale: boolean;
  }[];
  board: Board;
  delivery_stats: { delivered: number; on_time: number };
  depot: Point;
  stops: Point[];
  drivers: string[];
  free: {
    driver: string;
    vehicle?: string;
    slots: number;
    payload_kg: number;
  }[];
  scheduled: boolean;
};
export const labels: Record<State, string> = {
  accepted: "Accepted",
  picking: "Picking",
  packed: "Packed",
  assigned: "Assigned",
  absent: "Customer absent",
  returning: "Returning",
  returned: "Returned",
  delivered: "Delivered",
  cancelled: "Cancelled",
};
export const time = (value?: string) =>
  value
    ? new Date(value).toLocaleTimeString("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Europe/Berlin",
      })
    : "—";
export const closed = (o: Order) =>
  ["delivered", "returned", "cancelled"].includes(o.state);
export function risk(o: Order, now: number): "exception" | "risk" | "normal" {
  if (closed(o)) return "normal";
  if (o.state === "absent" || o.state === "returning") return "exception";
  const deadline = Date.parse(o.due);
  // ETA is arrival. Allow the modeled two minutes of service before the deadline.
  return deadline - Math.max(now, o.eta ? Date.parse(o.eta) + 120000 : now) <=
    15 * 60000
    ? "risk"
    : "normal";
}
