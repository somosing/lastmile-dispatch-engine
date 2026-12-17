import { Resources, CashDesk } from "./Resources";
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Icon } from "./icons";
import { RouteMap } from "./RouteMap";
import { Driver } from "./Driver";
import { Forecast } from "./Forecast";
import { identityRequest } from "./auth";
import { Organisation, PasswordDialog } from "./Organisation";
import { closed, labels, risk, time } from "./types";
import type { Order, Overview, State } from "./types";
import "./style.css";

class RequestError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
async function request(
  key: string,
  path: string,
  post = false,
  body?: unknown,
) {
  const res = await fetch("/v1/depot" + path, {
    method: post ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + key,
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: "Request failed" }));
    throw new RequestError(
      typeof body.detail === "string" ? body.detail : "Request failed",
      res.status,
    );
  }
  return res.json();
}
type Tab =
  | "Overview"
  | "Orders"
  | "Warehouse"
  | "Exceptions"
  | "Organisation"
  | "Forecast";
const tabs: { name: Tab; icon: string }[] = [
  { name: "Overview", icon: "grid" },
  { name: "Orders", icon: "box" },
  { name: "Warehouse", icon: "warehouse" },
  { name: "Exceptions", icon: "alert" },
  { name: "Forecast", icon: "clock" },
];
const titles: Record<Tab, string> = {
  Overview: "Operations overview",
  Orders: "Order board",
  Warehouse: "Warehouse workload",
  Exceptions: "Delivery exceptions",
  Organisation: "Organisation settings",
  Forecast: "Demand & staffing",
};
function Stat({
  icon,
  label,
  value,
  detail,
  tone = "",
}: {
  icon: string;
  label: string;
  value: string | number;
  detail: string;
  tone?: string;
}) {
  return (
    <article className={"stat " + tone}>
      <div className="stat-top">
        <span>{label}</span>
        <span className="stat-icon">
          <Icon name={icon} />
        </span>
      </div>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}
function App() {
  const [key, setKey] = useState("");
  const [entry, setEntry] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [demo, setDemo] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [data, setData] = useState<Overview>();
  const [tab, setTab] = useState<Tab>("Overview");
  const [selected, setSelected] = useState<string>();
  const [older, setOlder] = useState<Order[]>([]);
  const [historyBefore, setHistoryBefore] = useState<number | null>();
  const [historyBusy, setHistoryBusy] = useState(false);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [traffic, setTraffic] = useState("1");
  const [updated, setUpdated] = useState<number>(Date.now());
  const [now, setNow] = useState(Date.now());
  const generation = useRef(0);
  const inFlight = useRef(false);
  const refresh = useCallback(
    async (credential: string, dispatch = false, factor = 1) => {
      const token = generation.current;
      while (inFlight.current) {
        await new Promise((resolve) => window.setTimeout(resolve, 50));
        if (token !== generation.current) return;
      }
      inFlight.current = true;
      try {
        if (dispatch)
          await request(credential, "/dispatch", true, {
            traffic_factor: factor,
          });
        const next: Overview = await request(credential, "/overview");
        if (token === generation.current) {
          setData(next);
          setUpdated(Date.now());
          setError("");
        }
      } catch (e) {
        if (token === generation.current) {
          if (e instanceof RequestError && e.status === 401) {
            generation.current++;
            setKey("");
            setData(undefined);
            setSelected(undefined);
            setBusy(false);
            setError("Session expired. Sign in again.");
          } else setError(e instanceof Error ? e.message : "Connection failed");
        }
      } finally {
        inFlight.current = false;
        if (token === generation.current) setBusy(false);
      }
    },
    [],
  );
  useEffect(() => {
    if (!key) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
      void refresh(key);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [key, refresh]);
  function signOut() {
    if (key.startsWith("lm_"))
      void identityRequest("/v1/auth/logout", key).catch(() => {});
    setPassword("");
    setEmail("");
    setChangingPassword(false);
    generation.current++;
    setKey("");
    setEntry("");
    setData(undefined);
    setError("");
    setSelected(undefined);
    setOlder([]);
    setHistoryBefore(undefined);
    setHistoryBusy(false);
    setTab("Overview");
    setBusy(false);
    setFilter("all");
  }
  async function login(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      let credential = entry.trim();
      if (!demo) {
        const session = await identityRequest("/v1/auth/login", "", {
          email,
          password,
        });
        credential = session.token;
        if (session.role !== "dispatch") {
          await identityRequest("/v1/auth/logout", credential);
          throw new Error("Open the role console for this account.");
        }
      }
      const next: Overview = await request(credential, "/overview");
      generation.current++;
      setKey(credential);
      setEntry("");
      setPassword("");
      setEmail("");
      setData(next);
      setUpdated(Date.now());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  }
  function navigate(t: Tab) {
    setTab(t);
    setSelected(undefined);
    setFilter("all");
  }
  if (!data)
    return (
      <div className="login-shell">
        <div className="login-brand">
          <span className="brand-mark">LM</span>
          <b>LastMile</b>
        </div>
        <div className="login-card">
          <div className="eyebrow">Dispatcher workspace</div>
          <h1>Operations sign in</h1>
          <p>Sign in to view routes and manage your depot’s order queue.</p>
          <form onSubmit={login}>
            {demo ? (
              <>
                <label htmlFor="credential">Dispatch key</label>
                <input
                  id="credential"
                  type="password"
                  autoComplete="off"
                  required
                  value={entry}
                  onChange={(e) => setEntry(e.target.value)}
                />
              </>
            ) : (
              <>
                <label htmlFor="email">Email</label>
                <input
                  id="email"
                  type="email"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
                <label htmlFor="password">Password</label>
                <input
                  id="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </>
            )}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <button className="primary" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"} <Icon name="arrow" size={17} />
            </button>
            <button
              type="button"
              onClick={() => {
                setDemo(!demo);
                setError("");
              }}
            >
              {demo ? "Use email" : "Use demo key"}
            </button>
          </form>
          <p className="note">
            Your session stays in this tab until sign-out or refresh.
          </p>
          <a href="/console">
            Open customer, driver, warehouse or Care console →
          </a>
        </div>
      </div>
    );
  const seen = new Set(data.board.orders.map((o) => o.ref));
  const orders = [...data.board.orders, ...older.filter((o) => !seen.has(o.ref))];
  const active = orders.filter((o) => !closed(o));
  const delivered = data.delivery_stats.delivered;
  const ontime = data.delivery_stats.on_time;
  const cursor = historyBefore === undefined ? data.board.history_before : historyBefore;
  async function loadHistory() {
    if (!cursor || historyBusy) return;
    const generationAtStart = generation.current;
    setHistoryBusy(true);
    try {
      const page = await request(key, "/history?before=" + cursor);
      if (generationAtStart !== generation.current) return;
      setOlder((prev) => [...prev, ...page.orders.filter(
        (o: Order) => !prev.some((x) => x.ref === o.ref)
      )]);
      setHistoryBefore(page.history_before);
    } catch (e) {
      if (generationAtStart === generation.current)
        setError(e instanceof Error ? e.message : "History unavailable");
    } finally {
      if (generationAtStart === generation.current) setHistoryBusy(false);
    }
  }
  const exceptions = active
    .filter((o) => risk(o, now) !== "normal")
    .sort((a, b) => Date.parse(a.due) - Date.parse(b.due));
  const inCare = active.filter(
    (o) => o.state === "absent" || o.state === "returning",
  );
  const warehouse = orders.filter((o) =>
    ["accepted", "picking", "packed"].includes(o.state),
  );
  const count = (s: State) => orders.filter((o) => o.state === s).length;
  const selectedOrder = orders.find((o) => o.ref === selected);
  let rows =
    tab === "Exceptions"
      ? exceptions
      : tab === "Warehouse"
        ? warehouse
        : orders;
  if (filter !== "all") rows = rows.filter((o) => o.state === filter);
  const showOrder = (ref: string) => {
    setSelected(ref);
  };
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">LM</span>
          <div>
            <b>LastMile</b>
            <small>Operations</small>
          </div>
        </div>
        <div className="side-label">Workspace</div>
        <nav aria-label="Workspace">
          {[
            ...tabs,
            ...(data.can_manage
              ? [{ name: "Organisation" as Tab, icon: "warehouse" }]
              : []),
          ].map((t) => (
            <button
              key={t.name}
              className={tab === t.name ? "chosen" : ""}
              onClick={() => navigate(t.name)}
            >
              <Icon name={t.icon} />
              {t.name}
              {t.name === "Exceptions" && inCare.length > 0 && (
                <em>{inCare.length}</em>
              )}
            </button>
          ))}
        </nav>
        <div className="side-bottom">
          <small>ORGANISATION</small>
          <b>
            <Icon name="pin" size={16} /> {data.organisation}
          </b>
          <a href="/driver">
            Driver app <Icon name="arrow" size={15} />
          </a>
          <a href="/console">
            Role console <Icon name="arrow" size={15} />
          </a>
          {key.startsWith("lm_") && (
            <button onClick={() => setChangingPassword(true)}>
              Change password
            </button>
          )}
          <button onClick={signOut}>
            <Icon name="logout" size={17} /> Sign out
          </button>
        </div>
      </aside>
      <main className="workspace">
        <div className="topline">
          <span>
            Depot <b>/</b> {tab}
          </span>
          <span className="sync">
            <i /> Updated {time(new Date(updated).toISOString())}
          </span>
        </div>
        <div className="page-title">
          <div>
            <div className="eyebrow">{data.organisation} · Dispatch</div>
            <h1>{titles[tab]}</h1>
          </div>
          <div className="toolbar">
            <button
              onClick={() => {
                setBusy(true);
                void refresh(key);
              }}
              disabled={busy}
            >
              <Icon name="refresh" size={17} /> Refresh
            </button>
            <select
              aria-label="Traffic scenario"
              value={traffic}
              onChange={(e) => setTraffic(e.target.value)}
            >
              <option value="1">Normal · 1×</option>
              <option value="1.25">Busy · 1.25×</option>
              <option value="1.5">Heavy · 1.5×</option>
              <option value="2">Severe · 2×</option>
            </select>
            <button
              className="primary"
              disabled={busy || count("packed") === 0}
              onClick={() => {
                setBusy(true);
                void refresh(key, true, Number(traffic));
              }}
            >
              Plan &amp; assign <Icon name="arrow" size={17} />
            </button>
          </div>
        </div>
        {error && (
          <div role="alert" className="error">
            {error} <button onClick={() => setError("")}>Dismiss</button>
          </div>
        )}
        <div className="stats">
          <Stat
            icon="box"
            label="Active orders"
            value={active.length}
            detail="All open orders"
          />
          <Stat
            icon="clock"
            label="On-time delivery"
            value={
              delivered
                ? Math.round((100 * ontime) / delivered) + "%"
                : "—"
            }
            detail={ontime + " of " + delivered + " delivered · lifetime"}
          />
          <Stat
            icon="alert"
            label="Needs attention"
            value={exceptions.length}
            detail={inCare.length + " Care / return exceptions"}
            tone={exceptions.length ? "amber" : ""}
          />
          <Stat
            icon="warehouse"
            label="Available stock"
            value={data.board.stock ?? "—"}
            detail="Crates available to order"
          />
        </div>
        {tab === "Overview" && (
          <>
            <div className="overview-grid">
              <RouteMap
                data={data}
                token={key}
                selected={selected}
                onSelect={showOrder}
              />
              <section className="panel workload">
                <div className="eyebrow">
                  <Icon name="warehouse" size={15} /> Fulfilment
                </div>
                <h2>Warehouse workload</h2>
                <p className="muted">Orders awaiting dispatch</p>
                {(["accepted", "picking", "packed"] as State[]).map((s, i) => (
                  <div className="load-row" key={s}>
                    <div>
                      <span>{labels[s]}</span>
                      <b>{count(s)}</b>
                    </div>
                    <div className="track">
                      <i
                        style={{
                          width:
                            (100 * count(s)) / Math.max(warehouse.length, 1) +
                            "%",
                          background: ["#8295ac", "#d09b48", "#087d71"][i],
                        }}
                      />
                    </div>
                  </div>
                ))}
                <button
                  className="link-button"
                  onClick={() => navigate("Warehouse")}
                >
                  View workload <Icon name="arrow" size={16} />
                </button>
              </section>
            </div>
            <section className="panel fleet-panel">
              <div className="panel-head">
                <div>
                  <div className="eyebrow">
                    <Icon name="truck" size={15} /> Fleet
                  </div>
                  <h2>Vehicle workload</h2>
                </div>
              </div>
              <div className="fleet-grid">
                {data.drivers.map((d) => {
                  const jobs = active.filter((o) => o.driver === d);
                  const free = data.free.find((x) => x.driver === d);
                  const cap = free?.slots ?? jobs[0]?.vehicle_slots ?? 20;
                  const crates = jobs.reduce((sum, o) => sum + o.crates, 0);
                  return (
                    <article key={d}>
                      <div className="flex-row">
                        <b>Driver {d.split("-")[1]}</b>
                        <span>
                          {jobs.length
                            ? "Active"
                            : free
                              ? "Available"
                              : orders.some(
                                    (o) =>
                                      o.driver === d &&
                                      o.receipt &&
                                      !o.handover,
                                  )
                                ? "Handover due"
                                : "Off shift"}
                        </span>
                      </div>
                      <div className="track">
                        <i
                          style={{
                            width: Math.min(100, (100 * crates) / cap) + "%",
                            background: "#087d71",
                          }}
                        />
                      </div>
                      <small>
                        {jobs[0]?.vehicle || free?.vehicle || d} · {crates} /{" "}
                        {cap} slots · {jobs.length} open stops
                      </small>
                      {jobs.some((o) => o.state === "assigned") && (
                        <button
                          disabled={busy}
                          onClick={async () => {
                            setBusy(true);
                            try {
                              await identityRequest(
                                "/v1/depot/routes/" + d + "/replan",
                                key,
                                { traffic_factor: Number(traffic) },
                              );
                              await refresh(key);
                            } catch (e) {
                              setError((e as Error).message);
                            } finally {
                              setBusy(false);
                            }
                          }}
                        >
                          Replan from GPS
                        </button>
                      )}
                    </article>
                  );
                })}
              </div>
            </section>
            <CashDesk data={data} token={key} onResolved={() => void refresh(key)} />
            <section className="panel risk-panel">
              <div className="panel-head">
                <div>
                  <div className="eyebrow">
                    <Icon name="alert" size={15} /> Priority queue
                  </div>
                  <h2>Deadline risks &amp; exceptions</h2>
                </div>
                <button
                  className="link-button"
                  onClick={() => navigate("Exceptions")}
                >
                  View all <Icon name="arrow" size={16} />
                </button>
              </div>
              {exceptions.length ? (
                <div className="risk-list">
                  {exceptions.slice(0, 4).map((o) => (
                    <button key={o.ref} onClick={() => showOrder(o.ref)}>
                      <b>{o.ref}</b>
                      <span>{labels[o.state]}</span>
                      <small>Due {time(o.due)}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="muted">
                  No current exceptions or deadlines within the risk threshold.
                </p>
              )}
            </section>
          </>
        )}
        {tab === "Organisation" && data.can_manage && (
          <>
            <Resources token={key} data={data} />
            <Organisation token={key} />
          </>
        )}
        {tab === "Forecast" && <Forecast token={key} />}
        {tab !== "Overview" && tab !== "Organisation" && tab !== "Forecast" && (
          <section className="panel">
            <div className="panel-head">
              <div>
                <div className="eyebrow">{rows.length} orders</div>
                <h2>{titles[tab]}</h2>
              </div>
              <select
                aria-label="Filter by state"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="all">All states</option>
                {Object.entries(labels).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Zone</th>
                    <th>Crates</th>
                    <th>State</th>
                    <th>Due</th>
                    <th>Driver</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((o) => (
                    <tr key={o.ref}>
                      <td>
                        <button
                          className="text-button"
                          onClick={() => showOrder(o.ref)}
                        >
                          {o.ref}
                        </button>
                      </td>
                      <td>Zone {o.stop}</td>
                      <td>{o.crates}</td>
                      <td>
                        <span className={"badge " + risk(o, now)}>
                          {labels[o.state]}
                        </span>
                      </td>
                      <td>{time(o.due)}</td>
                      <td>{o.driver ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!rows.length && <p className="muted">No matching orders.</p>}
            </div>
            {tab === "Orders" && cursor && (
              <button disabled={historyBusy} onClick={() => void loadHistory()}>
                {historyBusy ? "Loading…" : "Load older orders"}
              </button>
            )}
            {tab === "Orders" && <p className="muted">Open work and recent completed orders. Load older orders to extend the history.</p>}
          </section>
        )}
        {changingPassword && (
          <PasswordDialog
            token={key}
            onClose={() => setChangingPassword(false)}
            onChanged={signOut}
          />
        )}
        {selectedOrder && (
          <OrderDetail
            order={selectedOrder}
            onClose={() => setSelected(undefined)}
          />
        )}
        <footer>LastMile Operations · Refreshes every 5 seconds</footer>
      </main>
    </div>
  );
}
function OrderDetail({
  order: o,
  onClose,
}: {
  order: Order;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
    >
      <div className="detail-head">
        <div>
          <div className="eyebrow">Order details</div>
          <h2>{o.ref}</h2>
        </div>
        <button onClick={onClose} aria-label="Close order details">
          ×
        </button>
      </div>
      <span className={"badge " + risk(o, Date.now())}>{labels[o.state]}</span>
      <dl>
        <div>
          <dt>Delivery zone</dt>
          <dd>Zone {o.stop}</dd>
        </div>
        <div>
          <dt>Crates</dt>
          <dd>{o.crates}</dd>
        </div>
        <div>
          <dt>Deadline</dt>
          <dd>{time(o.due)}</dd>
        </div>
        <div>
          <dt>Planned arrival</dt>
          <dd>{time(o.eta)}</dd>
        </div>
        <div>
          <dt>Driver</dt>
          <dd>{o.driver ?? "Unassigned"}</dd>
        </div>
        {o.initial_eta && (
          <div>
            <dt>Original arrival</dt>
            <dd>{time(o.initial_eta)}</dd>
          </div>
        )}
      </dl>
      <h3>Order timeline</h3>
      <ol className="timeline">
        {o.events.map((e, i) => (
          <li key={i}>
            <b>{labels[e.state]}</b>
            <small>
              {time(e.at)} · {e.actor ?? "System"}
            </small>
          </li>
        ))}
      </ol>
      <a href="/console">Open role console →</a>
    </dialog>
  );
}
createRoot(document.getElementById("root")!).render(
  window.location.pathname === "/driver" ? <Driver /> : <App />,
);
