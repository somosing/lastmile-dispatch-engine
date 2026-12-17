import { useCallback, useEffect, useState } from "react";
import { identityRequest } from "./auth";

type Hour = {
  timestamp: string;
  expected: number;
  lower: number;
  upper: number;
  vans: number;
};
type Result = {
  hours: Hour[];
  rate: number;
  metrics: {
    evaluated_hours: number;
    mae: number;
    baseline_mae: number;
    wape: number | null;
    interval_radius: number;
  };
};
type Row = { timestamp: string; orders: number };
const local = (t: string) =>
  new Date(t).toLocaleString("en-GB", {
    timeZone: "Europe/Berlin",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });

function parseCsv(text: string): Row[] {
  const lines = text.trim().split(/\r?\n/);
  if (lines.shift()?.trim().toLowerCase() !== "timestamp,orders")
    throw Error("CSV must start with timestamp,orders.");
  return lines.map((line) => {
    const parts = line.split(",").map((x) => x.trim());
    if (parts.length !== 2 || !parts[0] || !/^\d+$/.test(parts[1]))
      throw Error("Each row needs an ISO timestamp and a whole order count.");
    return { timestamp: parts[0], orders: Number(parts[1]) };
  });
}
export function Forecast({ token }: { token: string }) {
  const [result, setResult] = useState<Result>();
  const [rate, setRate] = useState("4");
  const [seed, setSeed] = useState("42");
  const [history, setHistory] = useState<Row[]>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const run = useCallback(
    async (rows?: Row[], r = 4, s = 42) => {
      setBusy(true);
      setError("");
      try {
        const result: Result = rows
          ? await identityRequest("/v1/depot/forecast", token, {
              history: rows,
              rate: r,
              hours: 24,
            })
          : await identityRequest(
              "/v1/depot/forecast-demo?rate=" + r + "&seed=" + s,
              token,
              undefined,
              "GET",
            );
        setResult(result);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Forecast failed");
      } finally {
        setBusy(false);
      }
    },
    [token],
  );
  useEffect(() => {
    void run();
  }, [run]);
  const max = Math.max(1, ...(result?.hours.map((h) => h.upper) ?? [1]));
  return (
    <section className="panel forecast">
      <div className="eyebrow">Capacity planning</div>
      <h2>Hourly demand forecast</h2>
      <p className="muted">
        Estimate the next 24 hours and the number of vans needed at the upper
        demand bound.
      </p>
      <form
        className="member-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(history, Number(rate), Number(seed));
        }}
      >
        <label>
          Orders per van-hour
          <input
            type="number"
            min=".1"
            max="1000"
            step=".1"
            required
            value={rate}
            onChange={(e) => setRate(e.target.value)}
          />
        </label>
        {!history && (
          <label>
            Sample seed
            <input
              type="number"
              required
              value={seed}
              onChange={(e) => setSeed(e.target.value)}
            />
          </label>
        )}
        <button className="primary" disabled={busy}>
          Run forecast
        </button>
      </form>
      <div className="member-form">
        <label>
          Upload hourly CSV
          <input
            type="file"
            accept=".csv,text/csv"
            disabled={busy}
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              try {
                if (file.size > 1000000) throw Error("CSV exceeds 1 MB.");
                const rows = parseCsv(await file.text());
                if (rows.length < 504 || rows.length > 2160)
                  throw Error("Provide 21–90 days of hourly observations.");
                setHistory(rows);
                await run(rows, Number(rate), Number(seed));
              } catch (e) {
                setError(e instanceof Error ? e.message : "Invalid CSV");
              }
            }}
          />
        </label>
        {history && (
          <button
            disabled={busy}
            onClick={() => {
              setHistory(undefined);
              void run(undefined, Number(rate), Number(seed));
            }}
          >
            Use synthetic sample
          </button>
        )}
      </div>
      <p className="note">
        Source · {history ? "Uploaded hourly totals" : "Synthetic sample"}. CSV
        timestamps must include a timezone and cover consecutive UTC hours.
        Files are processed for this request only.
      </p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {result && (
        <>
          <div className="stats forecast-stats">
            <article className="stat">
              <small>Expected orders</small>
              <strong>
                {Math.round(result.hours.reduce((s, h) => s + h.expected, 0))}
              </strong>
              <small>Next 24 hours</small>
            </article>
            <article className="stat">
              <small>Peak vans</small>
              <strong>{Math.max(...result.hours.map((h) => h.vans))}</strong>
              <small>Upper bound ÷ rate</small>
            </article>
            <article className="stat">
              <small>Forecast MAE</small>
              <strong>{result.metrics.mae}</strong>
              <small>Orders per hour</small>
            </article>
            <article className="stat">
              <small>Previous-day MAE</small>
              <strong>{result.metrics.baseline_mae}</strong>
              <small>Same evaluation hours</small>
            </article>
          </div>
          <h3>Demand by hour</h3>
          <div
            className="forecast-chart"
            role="img"
            aria-label="Hourly forecast with upper bounds"
          >
            {result.hours.map((h) => (
              <div
                key={h.timestamp}
                className="forecast-bar"
                title={
                  local(h.timestamp) +
                  ": " +
                  h.expected +
                  " orders, " +
                  h.lower +
                  "–" +
                  h.upper
                }
              >
                <i style={{ height: (100 * h.upper) / max + "%" }}>
                  <b
                    style={{
                      height: (100 * h.expected) / Math.max(h.upper, 1) + "%",
                    }}
                  />
                </i>
              </div>
            ))}
          </div>
          <p className="note">
            Dark bars show expected orders. Light bars extend to the upper
            bound. Bounds use recent one-hour errors and may miss demand shifts.
          </p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Berlin time</th>
                  <th>Expected</th>
                  <th>Range</th>
                  <th>Vans</th>
                </tr>
              </thead>
              <tbody>
                {result.hours.map((h) => (
                  <tr key={h.timestamp}>
                    <td>{local(h.timestamp)}</td>
                    <td>{h.expected}</td>
                    <td>
                      {h.lower}–{h.upper}
                    </td>
                    <td>{h.vans}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">
            Rolling one-hour backtest over {result.metrics.evaluated_hours}{" "}
            hours. Staffing is a capacity estimate, not a shift schedule.
          </p>
        </>
      )}
    </section>
  );
}
