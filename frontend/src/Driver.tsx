import { useCallback, useEffect, useRef, useState } from "react";
import { identityRequest } from "./auth";
import { labels, time } from "./types";
import type { Board, Order } from "./types";
import { pendingStop, save, clear, sync, type Command } from "./outbox";
import { Icon } from "./icons";

async function depotRequest(
  token: string,
  path = "",
  body?: unknown,
  method = "GET",
) {
  return identityRequest("/v1/depot" + path, token, body, method);
}

export function Driver() {
  const [token, setToken] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [demoKey, setDemoKey] = useState("");
  const [demo, setDemo] = useState(false);
  const [board, setBoard] = useState<Board>();
  const [sharing, setSharing] = useState(false);
  const [locationStatus, setLocationStatus] = useState("Location off");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const watch = useRef<number | undefined>(undefined);
  const pending = useRef<Promise<void>>(Promise.resolve());
  const lastSent = useRef(0);
  const generation = useRef(0);
  const work =
    board?.orders.filter((o) =>
      ["assigned", "absent", "returning"].includes(o.state),
    ) ?? [];
  const stopSharing = useCallback(async (credential: string) => {
    generation.current++;
    if (watch.current !== undefined)
      navigator.geolocation.clearWatch(watch.current);
    watch.current = undefined;
    setSharing(false);
    setLocationStatus("Location off");
    await pending.current.catch(() => {});
    if (credential) {
      try {
        await depotRequest(credential, "/location", undefined, "DELETE");
      } catch {
        setError(
          "Could not clear the last position. It will become stale automatically.",
        );
      }
    }
  }, []);
  const [scope, setScope] = useState("");
  const [queued, setQueued] = useState<Command>();
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!token || !scope) return;
    let live = true;
    let running = false;
    const poll = async () => {
      if (running) return;
      running = true;
      try {
        const item = pendingStop(scope);
        if (live) setQueued(item);
        if (item) {
          const message = await sync(scope, token, item);
          if (!live) return;
          setNotice(message);
          if (message) return;
        }
        const next: Board = await depotRequest(token);
        if (live) {
          setBoard(next);
          setQueued(pendingStop(scope));
          setNotice("");
          setError("");
        }
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "Refresh failed");
      } finally { running = false; }
    };
    void poll();
    const timer = window.setInterval(poll, 5000);
    window.addEventListener("online", poll);
    return () => {
      live = false;
      window.clearInterval(timer);
      window.removeEventListener("online", poll);
    };
  }, [token, scope, queued?.body.command_id]);
  const openCount = work.length;
  useEffect(() => {
    if (token && sharing && openCount === 0) void stopSharing(token);
  }, [token, sharing, openCount, stopSharing]);
  useEffect(() => {
    if (!token || !sharing) return;
    const onHide = () => {
      if (watch.current !== undefined)
        navigator.geolocation.clearWatch(watch.current);
      generation.current++;
      void fetch("/v1/depot/location", {
        method: "DELETE",
        headers: { Authorization: "Bearer " + token },
        keepalive: true,
      });
    };
    window.addEventListener("pagehide", onHide);
    return () => window.removeEventListener("pagehide", onHide);
  }, [token, sharing]);
  async function login(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    let credential = "";
    try {
      credential = demo
        ? demoKey.trim()
        : (await identityRequest("/v1/auth/login", "", { email, password }))
            .token;
      const me = await identityRequest(
        "/v1/auth/me",
        credential,
        undefined,
        "GET",
      );
      if (me.role !== "driver") throw Error("A driver account is required.");
      const next: Board = await depotRequest(credential);
      if (!me.queue_scope) throw Error("Update the driver API before signing in.");
      setQueued(pendingStop(me.queue_scope));
      setScope(me.queue_scope);
      setToken(credential);
      setBoard(next);
      setPassword("");
      setDemoKey("");
      setEmail("");
    } catch (e) {
      if (credential.startsWith("lm_"))
        void identityRequest("/v1/auth/logout", credential).catch(() => {});
      setError(e instanceof Error ? e.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  }
  function startSharing() {
    if (!navigator.geolocation) {
      setError("Location is unavailable on this device.");
      return;
    }
    setError("");
    setSharing(true);
    setLocationStatus("Requesting location permission…");
    const id = ++generation.current;
    lastSent.current = 0;
    watch.current = navigator.geolocation.watchPosition(
      (pos) => {
        if (id !== generation.current || Date.now() - lastSent.current < 15000)
          return;
        lastSent.current = Date.now();
        const { latitude: lat, longitude: lon, accuracy } = pos.coords;
        pending.current = depotRequest(
          token,
          "/location",
          { lat, lon, accuracy },
          "POST",
        )
          .then(() => {
            if (id === generation.current)
              setLocationStatus(
                "Sharing · last sent " + time(new Date().toISOString()),
              );
          })
          .catch((e) => {
            if (id === generation.current) {
              setError(e.message);
              void stopSharing(token);
            }
          });
      },
      (err) => {
        if (id !== generation.current) return;
        setError(err.message);
        void stopSharing(token);
      },
      { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 },
    );
  }
  async function signOut(all = false) {
    if (sharing) await stopSharing(token);
    if (all) {
      try { await identityRequest("/v1/auth/logout-all", token); }
      catch { setError("Could not revoke sessions. Reconnect and retry."); return; }
    } else if (token.startsWith("lm_"))
      await identityRequest("/v1/auth/logout", token).catch(() => {});
    setScope(""); setQueued(undefined); setNotice("");
    setToken("");
    setBoard(undefined);
    setError("");
  }
  async function change(
    o: Order,
    action: "deliver" | "absent",
    cash?: Payment,
  ) {
    setBusy(true);
    setError("");
    try {
      const item = { ref: o.ref, created: Date.now(),
        body: { command_id: crypto.randomUUID(), version: o.version, action, cash } };
      save(scope, item);
      setQueued(item);
      setNotice("Saving stop…");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }
  if (!board)
    return (
      <div className="login-shell">
        <div className="login-brand">
          <span className="brand-mark">LM</span>
          <b>LastMile</b>
        </div>
        <div className="login-card">
          <div className="eyebrow">Driver workspace</div>
          <h1>Driver sign in</h1>
          <form onSubmit={login}>
            {demo ? (
              <label>
                Driver key
                <input
                  type="password"
                  required
                  value={demoKey}
                  onChange={(e) => setDemoKey(e.target.value)}
                />
              </label>
            ) : (
              <>
                <label>
                  Email
                  <input
                    type="email"
                    autoComplete="username"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </label>
                <label>
                  Password
                  <input
                    type="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </label>
              </>
            )}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <button className="primary" disabled={busy}>
              Sign in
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
          <a href="/console">Role console →</a>
        </div>
      </div>
    );
  const assigned = work
    .filter((o) => o.state === "assigned")
    .sort((a, b) => (a.position ?? 0) - (b.position ?? 0));
  return (
    <main className="driver-page">
      <header className="driver-header">
        <div className="brand">
          <span className="brand-mark">LM</span>
          <div>
            <b>LastMile</b>
            <small>Driver · {board.name}</small>
          </div>
        </div>
        <button onClick={() => void signOut()}>Sign out</button>
      </header>
      {token.startsWith("lm_") && <button onClick={() => void signOut(true)}>Sign out all devices</button>}
      {queued && <section className="panel" role="status">
        <b>{queued.ref} · {queued.body.action} pending</b>
        <p>{notice || "Waiting for server confirmation. Do not collect cash twice."}</p>
        {notice.startsWith("Review") || notice.includes("expired") ?
          <button onClick={() => {
            if (!confirm("Confirmed with dispatch? This discards the saved update on this device.")) return;
            clear(scope, queued);
            setQueued(pendingStop(scope));
            setNotice("");
          }}>Clear after review</button> : null}
      </section>}
      <p className="note">
        Review stops while safely parked. Location sharing works while this page
        is open.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="panel">
        <div className="eyebrow">
          <Icon name="pin" size={15} /> Location
        </div>
        <h2>{locationStatus}</h2>
        <p className="muted">
          Share your position with dispatch during active deliveries. You can
          stop at any time.
        </p>
        <button
          className={sharing ? "" : "primary"}
          disabled={!sharing && !openCount}
          onClick={() => (sharing ? void stopSharing(token) : startSharing())}
        >
          {sharing ? "Stop sharing" : "Share location"}
        </button>
        {!openCount && (
          <p className="note">
            Location is available when you have an active assignment.
          </p>
        )}
      </section>
      <section className="panel">
        <div className="eyebrow">
          <Icon name="truck" size={15} /> Route
        </div>
        <h2>My deliveries</h2>
        {!work.length && <p className="muted">No active deliveries.</p>}
        {[...assigned, ...work.filter((o) => o.state !== "assigned")].map(
          (o) => (
            <article className="driver-stop" key={o.ref}>
              <div className="flex-row">
                <b>
                  {o.ref} · Zone {o.stop}
                </b>
                <span>{labels[o.state]}</span>
              </div>
              <p>
                {o.vehicle && (
                  <strong>
                    {o.vehicle} · {Math.ceil((o.grams ?? 0) / 100) / 10} kg
                    <br />
                  </strong>
                )}
                {o.point && (
                  <a
                    href={`geo:${o.point[0]},${o.point[1]}?q=${o.point[0]},${o.point[1]}`}
                  >
                    Open in maps
                    <br />
                  </a>
                )}
                {o.address && (
                  <strong>
                    {o.address}
                    <br />
                  </strong>
                )}
                {o.items?.map((i) => (
                  <span key={i.sku}>
                    {i.qty} × {i.name} · {i.pack}
                    <br />
                  </span>
                ))}
                {o.crates} {o.items ? "load slots" : "crates"} · Due{" "}
                {time(o.due)} · ETA {time(o.eta)}
              </p>
              {o.state === "assigned" && o === assigned[0] && !queued && (
                <>
                  {o.payment === "cash" ? (
                    <PaymentForm
                      key={o.ref}
                      busy={busy}
                      order={o}
                      onPay={(c) => void change(o, "deliver", c)}
                    />
                  ) : (
                    <button
                      className="primary"
                      disabled={busy}
                      onClick={() => void change(o, "deliver")}
                    >
                      Confirm delivery
                    </button>
                  )}
                  <button
                    disabled={busy}
                    onClick={() => void change(o, "absent")}
                  >
                    Customer absent
                  </button>
                </>
              )}
              {o.state === "absent" && (
                <p className="note">Awaiting Care decision.</p>
              )}
              {o.state === "returning" && (
                <p className="note">Return crates to the warehouse.</p>
              )}
            </article>
          ),
        )}
      </section>
    </main>
  );
}

type Payment = { cents: number; empties: { sku: string; qty: number }[] };
function PaymentForm({
  order,
  busy,
  onPay,
}: {
  order: Order;
  busy: boolean;
  onPay: (p: Payment) => void;
}) {
  const [qty, set] = useState<Record<string, number>>({});
  const packs = order.items!.filter((i) => i.pfand > 0);
  const credit = packs.reduce((c, i) => c + (qty[i.sku] || 0) * i.pfand, 0);
  const cents = order.total! - credit;
  const euro = (v: number) =>
    (v / 100).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
  return (
    <form
      className="cash-form"
      onSubmit={(e) => {
        e.preventDefault();
        onPay({
          cents,
          empties: packs
            .filter((i) => qty[i.sku] > 0)
            .map((i) => ({ sku: i.sku, qty: qty[i.sku] })),
        });
      }}
    >
      <b>Cash on delivery · {euro(order.total!)}</b>
      {packs.map((i) => (
        <label key={i.sku}>
          Empty packs · {i.sku} · {i.pack} · {euro(i.pfand)} each
          <input
            type="number"
            min="0"
            max={i.qty}
            required
            defaultValue="0"
            onChange={(e) => set({ ...qty, [i.sku]: Number(e.target.value) })}
          />
        </label>
      ))}
      <span>Return credit {euro(credit)}</span>
      <b>Collect {euro(cents)}</b>
      <button className="primary" disabled={busy}>
        Confirm {euro(cents)} received & deliver
      </button>
    </form>
  );
}
