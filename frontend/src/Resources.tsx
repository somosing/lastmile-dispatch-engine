import { useEffect, useState } from "react";
import { identityRequest } from "./auth";
import type { Overview } from "./types";
type Shift = {
  vehicle: string;
  driver: string;
  slots: number;
  payload_kg: number;
  start: string;
  end: string;
};
type Address = { postcode: string; street: string; lat: number; lon: number };
type Rules = {
  billing?: {
    issuer: string;
    tax_id: string;
    deposit_rate: number;
    rates: Record<string, number>;
  } | null;
  version: number;
  scheduled: boolean;
  strict: boolean;
  addresses: Address[];
  shifts: Shift[];
};
const endpoint = "/v1/organisation/resources";
export function Resources({ token, data }: { token: string; data: Overview }) {
  const [cfg, set] = useState<Rules>(),
    [msg, say] = useState(""),
    [busy, lock] = useState(false);
  const load = () =>
    identityRequest(endpoint, token, undefined, "GET")
      .then(set)
      .catch((e) => say(e.message));
  useEffect(() => {
    void load();
  }, [token]);
  if (!cfg) return <p>{msg || "Loading fleet…"}</p>;
  async function save() {
    lock(true);
    try {
      set(await identityRequest(endpoint, token, cfg));
      say("Saved · applies to new orders and plans");
    } catch (e) {
      say((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <section className="panel resources">
      <div className="eyebrow">Depot planning · revision {cfg.version}</div>
      <h2>Vehicles & shifts</h2>
      <p>
        Changes take effect when saved. Schedule vehicles before accepting
        orders. Use local browser time (
        {Intl.DateTimeFormat().resolvedOptions().timeZone}).
      </p>
      <label>
        <input
          type="checkbox"
          checked={cfg.scheduled}
          onChange={(e) => set({ ...cfg, scheduled: e.target.checked })}
        />{" "}
        Require an active shift at checkout and dispatch
      </label>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget),
            v = (k: string) => String(f.get(k));
          set({
            ...cfg,
            shifts: [
              ...cfg.shifts,
              {
                driver: v("driver"),
                vehicle: v("vehicle").toUpperCase(),
                slots: +v("slots"),
                payload_kg: +v("kg"),
                start: new Date(v("start")).toISOString(),
                end: new Date(v("end")).toISOString(),
              },
            ],
          });
          say("Shift added · save to apply");
        }}
      >
        <label>
          Driver
          <select name="driver" required>
            {data.drivers.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label>
          Vehicle
          <input
            name="vehicle"
            placeholder="MS-01"
            pattern="[A-Za-z0-9][A-Za-z0-9\-]{0,19}"
            required
          />
        </label>
        <label>
          Slots
          <input
            name="slots"
            type="number"
            defaultValue="20"
            min="1"
            max="20"
            required
          />
        </label>
        <label>
          Payload (kg)
          <input
            name="kg"
            type="number"
            defaultValue="400"
            min="1"
            max="3500"
            required
          />
        </label>
        <label>
          Start
          <input name="start" type="datetime-local" required />
        </label>
        <label>
          End
          <input name="end" type="datetime-local" required />
        </label>
        <button>Add shift</button>
      </form>
      {cfg.shifts.map((s, i) => (
        <div className="entry" key={i}>
          <b>
            {s.vehicle} · {s.driver}
          </b>{" "}
          {s.slots} slots · {s.payload_kg} kg ·{" "}
          {new Date(s.start).toLocaleString()} –{" "}
          {new Date(s.end).toLocaleString()}{" "}
          <button
            onClick={() =>
              set({ ...cfg, shifts: cfg.shifts.filter((_, j) => i !== j) })
            }
          >
            Remove
          </button>
        </div>
      ))}
      <h2>Delivery directory · {cfg.addresses.length}</h2>
      <label>
        <input
          type="checkbox"
          checked={cfg.strict}
          onChange={(e) => set({ ...cfg, strict: e.target.checked })}
        />{" "}
        Only accept listed grocery addresses
      </label>
      <p>
        Enter one Münster address per line. Use approved coordinates. Unlisted
        addresses use zone centres when the restriction is off.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const rows = String(f.get("rows"))
            .trim()
            .split(/\r?\n/)
            .map((line) => line.split(";").map((x) => x.trim()));
          if (
            rows.some(
              (r) =>
                r.length !== 4 ||
                !r[0] ||
                !r[1] ||
                !Number.isFinite(+r[2]) ||
                !Number.isFinite(+r[3]),
            )
          )
            return say("Check the four columns");
          const addresses = rows.map(([postcode, street, lat, lon]) => ({
            postcode,
            street,
            lat: +lat,
            lon: +lon,
          }));
          set({ ...cfg, addresses: [...cfg.addresses, ...addresses] });
          e.currentTarget.reset();
          say("Addresses added · save to apply");
        }}
      >
        <label>
          Postcode · street and number · latitude · longitude
          <textarea
            name="rows"
            required
            placeholder="48143;Testweg 4;51.962;7.631"
          />
        </label>
        <button>Add addresses</button>
      </form>
      <details>
        <summary>Review directory</summary>
        {cfg.addresses.map((x, i) => (
          <div key={i} className="entry">
            {x.street} · {x.postcode} · {x.lat}, {x.lon}{" "}
            <button
              onClick={() =>
                set({
                  ...cfg,
                  addresses: cfg.addresses.filter((_, j) => i !== j),
                })
              }
            >
              Remove
            </button>
          </div>
        ))}
      </details>
      <h2>Invoice drafts</h2>
      <p>
        Optional · supply reviewed rates in basis points for every SKU. Missing
        rates block checkout. Drafts require review before fiscal use.
      </p>
      <label>
        <input
          type="checkbox"
          checked={!!cfg.billing}
          onChange={(e) =>
            set({
              ...cfg,
              billing: e.target.checked
                ? { issuer: "", tax_id: "", deposit_rate: 0, rates: {} }
                : null,
            })
          }
        />{" "}
        Generate invoice drafts at settlement
      </label>
      {cfg.billing && (
        <div key={cfg.version}>
          <label>
            Issuer and postal address
            <input
              value={cfg.billing.issuer}
              onChange={(e) =>
                set({
                  ...cfg,
                  billing: { ...cfg.billing!, issuer: e.target.value },
                })
              }
            />
          </label>
          <label>
            Tax reference
            <input
              value={cfg.billing.tax_id}
              onChange={(e) =>
                set({
                  ...cfg,
                  billing: { ...cfg.billing!, tax_id: e.target.value },
                })
              }
            />
          </label>
          <label>
            Deposit rate in basis points
            <input
              type="number"
              min="0"
              max="10000"
              value={cfg.billing.deposit_rate}
              onChange={(e) =>
                set({
                  ...cfg,
                  billing: {
                    ...cfg.billing!,
                    deposit_rate: Number(e.target.value),
                  },
                })
              }
            />
          </label>
          <label>
            SKU and rate per line · example W01=1900
            <textarea
              defaultValue={Object.entries(cfg.billing.rates)
                .map(([k, v]) => k + "=" + v)
                .join("\n")}
              onChange={(e) => {
                const rows = e.target.value.trim().split(/\r?\n/);
                const valid = rows.every((r) => /^[A-Z0-9_-]+=\d+$/.test(r));
                set({
                  ...cfg,
                  billing: {
                    ...cfg.billing!,
                    rates: valid
                      ? Object.fromEntries(
                          rows.map((r) => {
                            const [k, v] = r.split("=");
                            return [k, Number(v)];
                          }),
                        )
                      : {},
                  },
                });
              }}
            />
          </label>
        </div>
      )}
      <p role="status">{msg}</p>
      <button className="primary" disabled={busy} onClick={save}>
        Save depot settings
      </button>{" "}
      <button
        disabled={busy}
        onClick={() => {
          say("");
          void load();
        }}
      >
        Discard & reload
      </button>
    </section>
  );
}

export function CashDesk({ data, token, onResolved }: {
  data: Overview; token: string; onResolved: () => void;
}) {
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  async function resolve(ref: string, reason: string) {
    setSaving(true);
    setError("");
    try {
      await identityRequest("/v1/depot/orders/" + ref + "/resolve-handover", token, { reason });
      setNotice("Resolved " + ref);
      onResolved();
    } catch (e) { setError((e as Error).message); }
    finally { setSaving(false); }
  }
  const rows = data.board.orders.filter((x) => x.receipt);
  if (!rows.length) return null;
  const euro = (c: number) =>
    (c / 100).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
  const sum = rows.reduce((n, x) => n + x.receipt!.cents, 0);
  const counted = rows.reduce((n, x) => n + (x.handover?.cents || 0), 0);
  return (
    <section className="panel resources">
      <div className="eyebrow">Cash on delivery · recent and unresolved</div>
      <h2>
        {euro(counted)} counted / {euro(sum)} reported
      </h2>
      <p>
        {rows.filter((x) => !x.handover).length} pending ·{" "}
        {rows.filter((x) => x.handover && !x.handover.matched && !x.handover.resolution).length}{" "}
        discrepancies · {euro(rows.reduce((n, x) => n + x.receipt!.credit, 0))}{" "}
        Pfand credited
      </p>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      <details>
        <summary>Review payments and returns</summary>
        {rows.map((o) => (
          <div key={o.ref} className="entry">
            <b>
              {o.ref} · {o.driver}
            </b>{" "}
            {euro(o.receipt!.cents)} ·{" "}
            {o.handover
              ? o.handover.matched
                ? "Matched"
                : o.handover.resolution ? "Resolved variance " + euro(o.handover.variance) : "Check variance " + euro(o.handover.variance)
              : "Awaiting handover"}{" "}
            {o.handover && !o.handover.matched && (
              o.handover.resolution
                ? <p>Resolved · {o.handover.resolution.reason}</p>
                : <form onSubmit={e => {
                    e.preventDefault();
                    const reason = String(new FormData(e.currentTarget).get("reason"));
                    void resolve(o.ref, reason);
                  }}>
                    <label>Resolution reason<input name="reason" minLength={10} maxLength={500} required /></label>
                    <button disabled={saving}>Resolve discrepancy</button>
                  </form>
            )}
            · Expected empties{" "}
            {o.receipt!.empties.map((i) => i.qty + " × " + i.sku).join(", ") ||
              "none"}{" "}
            · Counted{" "}
            {o.handover
              ? Object.entries(o.handover.empties)
                  .map(([k, v]) => v + " × " + k)
                  .join(", ") || "none"
              : "—"}
          </div>
        ))}
      </details>
    </section>
  );
}
