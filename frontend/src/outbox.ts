import { identityRequest, HttpError } from "./auth";

export type Command = {
  ref: string;
  created: number;
  body: {
    command_id: string;
    action: "deliver" | "absent";
    version: number;
    cash?: { cents: number; empties: { sku: string; qty: number }[] };
  };
};

// Never cache credentials, customer details, GPS or the order board.
const prefix = (scope: string) => "lm.driver.v1." + scope + ".";
export function pendingStop(scope: string): Command | undefined {
  const key = Object.keys(localStorage).find(k => k.startsWith(prefix(scope)));
  if (!key) return;
  const item: Command = JSON.parse(localStorage.getItem(key)!);
  if (!item?.body?.command_id || key !== prefix(scope) + item.body.command_id ||
      !Number.isFinite(item.created) || !/^MS-\d+$/.test(item.ref))
    throw Error("Invalid saved stop. Contact dispatch.");
  return item;
}

export function save(scope: string, command: Command) {
  if (pendingStop(scope)) throw Error("Resolve the pending stop first.");
  localStorage.setItem(prefix(scope) + command.body.command_id, JSON.stringify(command));
}

export function clear(scope: string, command: Command) {
  localStorage.removeItem(prefix(scope) + command.body.command_id);
}

export async function sync(scope: string, token: string, command: Command) {
  const age = Date.now() - command.created;
  if (age < 0 || age > 30 * 60_000)
    return "Saved stop expired. Verify with dispatch before clearing.";
  try {
    await identityRequest("/v1/depot/orders/" + command.ref, token, command.body);
    clear(scope, command);
    return "";
  } catch (e) {
    if (e instanceof HttpError && e.status < 500) {
      if (e.status === 401) return "Sign in again to sync this stop.";
      return "Review with dispatch before clearing. " + e.message;
    }
    return "Stop saved on this device. Retrying automatically.";
  }
}
