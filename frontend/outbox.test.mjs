import assert from "node:assert/strict";
import { createServer } from "vite";

const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, hmr: false } });
try {
  const { pendingStop, save, clear, sync } = await server.ssrLoadModule("/src/outbox.ts");
  globalThis.localStorage = {
    getItem(k) { return this[k]; },
    setItem(k, v) { this[k] = v; },
    removeItem(k) { delete this[k]; },
  };
  const command = {
    ref: "MS-1001", created: Date.now(),
    body: { command_id: "one", version: 4, action: "deliver", cash: { cents: 850, empties: [] } },
  };
  save("driver", command);
  assert.throws(() => save("driver", command));
  assert.equal(pendingStop("other"), undefined);
  const attempts = [];
  globalThis.fetch = async (_, options) => {
    attempts.push(options.body);
    throw Error("offline");
  };
  assert.match(await sync("driver", "secret", command), /Retrying/);
  assert.deepEqual(pendingStop("driver"), command);
  assert(!JSON.stringify(localStorage).includes("secret"));
  globalThis.fetch = async (_, options) => {
    attempts.push(options.body);
    return Response.json({});
  };
  assert.equal(await sync("driver", "secret", pendingStop("driver")), "");
  assert.equal(attempts[0], attempts[1]);
  assert.equal(pendingStop("driver"), undefined);
  save("driver", command);
  globalThis.fetch = async () => Response.json({}, {status:409});
  assert.match(await sync("driver", "secret", command), /Review/);
  assert.deepEqual(pendingStop("driver"), command);
  assert.match(await sync("driver", "secret", {...command, created: 1}), /expired/);
  clear("driver", command);
  console.log("PASS driver queue, isolation, replay, conflict and expiry");
} finally {
  await server.close();
}
