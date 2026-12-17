import { useCallback, useEffect, useState } from "react";
import { identityRequest } from "./auth";
import type { Member } from "./auth";

export function Organisation({ token }: { token: string }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("customer");
  const [reset, setReset] = useState<string>();
  const [replacement, setReplacement] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    const list: Member[] = await identityRequest(
      "/v1/organisation/members",
      token,
      undefined,
      "GET",
    );
    setMembers(list);
  }, [token]);
  useEffect(() => {
    void load().catch((e) => setError(e.message));
  }, [load]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel organisation">
      <div className="eyebrow">Access management</div>
      <h2>Organisation members</h2>
      <p className="muted">
        Create individual accounts and manage access to this depot.
      </p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <form
        className="member-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            await identityRequest("/v1/organisation/members", token, {
              email,
              password,
              role,
            });
            setEmail("");
            setPassword("");
          });
        }}
      >
        <label>
          Email
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label>
          Initial password
          <input
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {["customer", "driver", "warehouse", "care", "dispatch"].map(
              (r) => (
                <option key={r}>{r}</option>
              ),
            )}
          </select>
        </label>
        <button className="primary" disabled={busy}>
          Create member
        </button>
      </form>
      <p className="note">
        Share initial passwords through a trusted channel. Members can change
        them after signing in.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Member</th>
              <th>Role</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {members.map((m) => (
              <tr key={m.id}>
                <td>
                  <b>{m.email}</b>
                  <br />
                  <small>
                    {m.name}
                    {m.admin ? " · Administrator" : ""}
                  </small>
                </td>
                <td>{m.role}</td>
                <td>{m.active ? "Active" : "Disabled"}</td>
                <td>
                  {!m.admin && (
                    <div className="member-actions">
                      <button
                        disabled={busy}
                        onClick={() =>
                          void run(async () => {
                            await identityRequest(
                              "/v1/organisation/members/" + m.id + "/status",
                              token,
                              { active: !m.active },
                            );
                          })
                        }
                      >
                        {m.active ? "Disable" : "Enable"}
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => {
                          setReset(m.id);
                          setReplacement("");
                        }}
                      >
                        Reset password
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {reset && (
        <form
          className="member-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              await identityRequest(
                "/v1/organisation/members/" + reset + "/password",
                token,
                { password: replacement },
              );
              setReset(undefined);
              setReplacement("");
            });
          }}
        >
          <label>
            New password for {members.find((m) => m.id === reset)?.email}
            <input
              type="password"
              minLength={12}
              maxLength={128}
              autoComplete="new-password"
              required
              value={replacement}
              onChange={(e) => setReplacement(e.target.value)}
            />
          </label>
          <button className="primary" disabled={busy}>
            Reset password
          </button>
          <button type="button" onClick={() => setReset(undefined)}>
            Cancel
          </button>
        </form>
      )}
    </section>
  );
}

export function PasswordDialog({
  token,
  onClose,
  onChanged,
}: {
  token: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <dialog open className="password-dialog" aria-label="Change password">
      <h2>Change password</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            await identityRequest("/v1/auth/password", token, {
              current,
              password,
            });
            onChanged();
          } catch (e) {
            setError(e instanceof Error ? e.message : "Request failed");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Current password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </label>
        <label>
          New password
          <input
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy}>
          Save and sign out
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </form>
    </dialog>
  );
}
