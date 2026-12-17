import { useMemo, useState } from "react";
import type { Order, Overview, Point } from "./types";
import { closed } from "./types";
import { Icon } from "./icons";
import { identityRequest } from "./auth";

const colors = ["#087d71", "#526cc7", "#be7729"];
export function RouteMap({
  data,
  token,
  selected,
  onSelect,
}: {
  data: Overview;
  token: string;
  selected?: string;
  onSelect: (ref: string) => void;
}) {
  const [driver, setDriver] = useState("all");
  const [zoom, setZoom] = useState(1);
  const [geometry, setGeometry] = useState<{ key: string; points: Point[] }>();
  const [loading, setLoading] = useState(false);
  const [routeError, setRouteError] = useState("");
  const routeKey =
    driver +
    ":" +
    data.board.orders
      .filter((o) => o.driver === driver && o.state === "assigned")
      .sort((a, b) => (a.position ?? 0) - (b.position ?? 0))
      .map((o) => o.ref)
      .join(",");
  async function loadRoad() {
    setLoading(true);
    setRouteError("");
    try {
      const result = await identityRequest(
        "/v1/depot/routes/" + driver + "/geometry",
        token,
        undefined,
        "GET",
      );
      setGeometry({ key: routeKey, points: result.points });
    } catch (e) {
      setRouteError(e instanceof Error ? e.message : "Road route unavailable");
    } finally {
      setLoading(false);
    }
  }
  const project = useMemo(() => {
    const points = [
      data.depot,
      ...data.stops,
      ...data.board.orders.flatMap((o) => (o.point ? [o.point] : [])),
    ];
    const cos = Math.cos((data.depot[0] * Math.PI) / 180);
    const xs = points.map((p) => p[1] * cos),
      ys = points.map((p) => p[0]);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2,
      cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const scale =
      Math.min(
        490 / (Math.max(...xs) - Math.min(...xs)),
        230 / (Math.max(...ys) - Math.min(...ys)),
      ) * zoom;
    return (p: Point): [number, number] => [
      320 + (p[1] * cos - cx) * scale,
      165 - (p[0] - cy) * scale,
    ];
  }, [data.depot, data.stops, data.board.orders, zoom]);
  const active = data.board.orders.filter((o) => !closed(o));
  const groups = data.drivers.map((d, i) => ({
    name: d,
    color: colors[i % colors.length],
    orders: active
      .filter((o) => o.driver === d && o.state === "assigned")
      .sort((a, b) => (a.position ?? 0) - (b.position ?? 0)),
  }));
  const coords = (o: Order) => project(o.point ?? data.stops[o.stop - 1]);
  const [dx, dy] = project(data.depot);
  return (
    <section className="panel map-panel">
      <div className="panel-head">
        <div>
          <div className="eyebrow">
            <Icon name="map" size={15} /> Route view
          </div>
          <h2>Planned routes</h2>
        </div>
        <select
          aria-label="Filter routes by driver"
          value={driver}
          onChange={(e) => setDriver(e.target.value)}
        >
          <option value="all">All drivers</option>
          {data.drivers.map((d) => (
            <option key={d} value={d}>
              Driver {d.split("-")[1]}
            </option>
          ))}
        </select>
      </div>
      {data.routing_mode === "osrm" && (
        <div className="road-controls">
          <button
            disabled={driver === "all" || loading}
            onClick={() => void loadRoad()}
          >
            {loading ? "Loading…" : "Load road route"}
          </button>
          <small>Choose a driver to load the planned road geometry.</small>
        </div>
      )}
      {routeError && (
        <p role="alert" className="error">
          {routeError}
        </p>
      )}
      <div className="map-wrap">
        <svg
          viewBox="0 0 640 330"
          role="img"
          aria-label="Schematic map of planned routes and delivery zones"
        >
          <defs>
            <pattern
              id="grid"
              width="32"
              height="32"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M32 0H0V32"
                fill="none"
                stroke="#d7e5df"
                strokeWidth="1"
              />
            </pattern>
            <pattern
              id="minor"
              width="8"
              height="8"
              patternUnits="userSpaceOnUse"
            >
              <circle cx="1" cy="1" r=".7" fill="#c6d9d1" />
            </pattern>
          </defs>
          <rect width="640" height="330" fill="#edf4ef" />
          <rect width="640" height="330" fill="url(#grid)" />
          <rect width="640" height="330" fill="url(#minor)" opacity=".6" />
          {data.stops.map((p, i) => {
            const [x, y] = project(p);
            return (
              <g key={i}>
                <circle
                  cx={x}
                  cy={y}
                  r="23"
                  fill="#dbe9df"
                  stroke="#c3d7ca"
                  strokeDasharray="3 4"
                />
                <text
                  x={x}
                  y={y + 36}
                  textAnchor="middle"
                  className="map-label"
                >
                  Zone {i + 1}
                </text>
              </g>
            );
          })}
          {groups
            .filter((g) => driver === "all" || driver === g.name)
            .map((g) => {
              const pts =
                geometry?.key === routeKey && driver === g.name
                  ? geometry.points.map(project)
                  : [[dx, dy], ...g.orders.map(coords)];
              return (
                g.orders.length > 0 && (
                  <polyline
                    key={g.name}
                    points={pts.map((p) => p.join(",")).join(" ")}
                    fill="none"
                    stroke={g.color}
                    strokeWidth="3.5"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                    opacity=".85"
                  />
                )
              );
            })}
          {data.positions
            .filter((p) => driver === "all" || p.driver === driver)
            .map((p) => {
              const [x, y] = project([p.lat, p.lon]);
              if (x < 12 || x > 628 || y < 12 || y > 318) return null;
              return (
                <g key={p.driver} transform={`translate(${x},${y})`}>
                  <title>
                    {p.driver} · {p.stale ? "Stale" : "Reported"} location ·
                    accuracy {Math.round(p.accuracy)} m
                  </title>
                  <circle
                    r="16"
                    fill={p.stale ? "#8b98a5" : "#124caa"}
                    stroke="white"
                    strokeWidth="3"
                  />
                  <path d="M-9-5H2V5H-9zM2-2H7L10 2V5H2z" fill="white" />
                </g>
              );
            })}
          {[
            ...new Map(
              active.map((o) => {
                const p = o.point ?? data.stops[o.stop - 1];
                return [p.join(","), p] as const;
              }),
            ).values(),
          ].map((p, i) => {
            const orders = active.filter(
              (o) =>
                (o.point ?? data.stops[o.stop - 1]).join(",") === p.join(",") &&
                (driver === "all" || o.driver === driver),
            );
            if (!orders.length) return null;
            const [x, y] = project(p),
              chosen = orders.find((o) => o.ref === selected) ?? orders[0];
            const color =
              groups.find((g) => g.name === chosen.driver)?.color ?? "#65758b";
            return (
              <g
                key={i}
                className="map-marker"
                role="button"
                tabIndex={0}
                aria-label={"Select " + chosen.ref}
                onClick={() => onSelect(chosen.ref)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelect(chosen.ref);
                  }
                }}
              >
                <circle
                  cx={x}
                  cy={y}
                  r={orders.some((o) => o.ref === selected) ? 17 : 13}
                  fill={color}
                  stroke="white"
                  strokeWidth="3"
                />
                <text
                  x={x}
                  y={y + 4}
                  fill="white"
                  fontSize="11"
                  fontWeight="700"
                  textAnchor="middle"
                >
                  {orders.length}
                </text>
              </g>
            );
          })}
          <g transform={`translate(${dx},${dy})`}>
            <rect
              x="-12"
              y="-12"
              width="24"
              height="24"
              rx="5"
              fill="#143a3d"
              stroke="white"
              strokeWidth="2"
            />
            <path
              d="M-7 5V-2L0-7 7-2V5H-7M-3 5V0H3V5"
              fill="none"
              stroke="white"
              strokeWidth="1.5"
            />
          </g>
          <text x={dx} y={dy - 19} textAnchor="middle" className="map-depot">
            Depot
          </text>
        </svg>
        <div className="zoom">
          <button
            aria-label="Zoom in"
            disabled={zoom >= 1.8}
            onClick={() => setZoom((z) => Math.min(1.8, z + 0.2))}
          >
            +
          </button>
          <button
            aria-label="Zoom out"
            disabled={zoom <= 0.8}
            onClick={() => setZoom((z) => Math.max(0.8, z - 0.2))}
          >
            −
          </button>
        </div>
      </div>
      <div className="map-legend">
        {groups.map((g) => (
          <span key={g.name}>
            <i style={{ background: g.color }} /> Driver {g.name.split("-")[1]}{" "}
            <b>{g.orders.length} stops</b>
          </span>
        ))}
      </div>
      <p className="note">
        Schematic view · lines show planned stop order. Vehicle markers use the
        latest voluntary driver report.{" "}
        {geometry?.key === routeKey
          ? "Road geometry is shown for the selected driver."
          : "Road geometry is not shown."}
      </p>
      {data.positions.length > 0 && (
        <div className="position-list">
          {data.positions
            .filter((p) => driver === "all" || p.driver === driver)
            .map((p) => (
              <span key={p.driver}>
                <b>{p.driver}</b> · {p.stale ? "Stale" : "Reported"} at{" "}
                {new Date(p.received * 1000).toLocaleTimeString("en-GB", {
                  timeZone: "Europe/Berlin",
                })}{" "}
                · ±{Math.round(p.accuracy)} m
              </span>
            ))}
        </div>
      )}
    </section>
  );
}
