// Execute the offline queue helpers from the actual browser source, without a DOM runtime.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("babycare/static/app.js", "utf8");
const start = source.indexOf("// Offline queue helpers");
const end = source.indexOf("// End offline queue helpers.");
assert.ok(start > 0 && end > start, "queue helper markers not found");
const c = vm.createContext({});
vm.runInContext(source.slice(start, end), c);
const mem = new Map();
const storage = {
  getItem: k => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => mem.set(k, String(v)),
  removeItem: k => mem.delete(k),
};
const me = { household: { id: "h1" }, user: { id: "u1" }, child: { id: "c1" } };
const key = "babycare.sync.v1.h1.u1.c1";
const item = (over = {}) => ({ id: "k1", path: "/events", method: "POST", body: { client_key: "k1" }, status: "pending", attempts: 1, nextAt: 0, ...over });

assert.equal(c.queueScope(me), key);
assert.equal(c.queueScope(null), null);

c.queueSave(storage, key, [item()]);
assert.deepEqual(JSON.parse(JSON.stringify(c.queueLoad(storage, key))), [item()]);
c.queueSave(storage, key, []);
assert.equal(mem.has(key), false);
assert.equal(c.queueLoad(storage, null).length, 0);
mem.set("broken", "{not json");
assert.equal(c.queueLoad(storage, "broken").length, 0);
mem.set("shape", JSON.stringify([null, {}, { id: "x" }]));
assert.equal(c.queueLoad(storage, "shape").length, 0);

assert.equal(c.queueDrop([item({ id: "k1" }), item({ id: "k2" })], "k1").map(x => x.id).join(), "k2");

assert.equal(c.queueDelay(0), 5000);
assert.equal(c.queueDelay(1), 10000);
assert.equal(c.queueDelay(4), 60000);
assert.equal(c.queueDelay(20), 60000);

const now = 1_000_000;
const pending = item({ id: "a", nextAt: 0 });
const later = item({ id: "b", nextAt: now + 1000 });
const failed = item({ id: "c", status: "failed", nextAt: 0 });
const conflict = item({ id: "d", status: "conflict", nextAt: 0 });
assert.equal(c.queueDue([pending, later, failed, conflict], false, now).map(x => x.id).join(), "a");
assert.equal(c.queueDue([pending, later, failed, conflict], true, now).map(x => x.id).join(), "a,b,c");
assert.equal(c.queueScope({ household: { id: "h" }, user: { id: "u" }, child: { id: "c" } }), "babycare.sync.v1.h.u.c");

console.log("Frontend offline queue scope/storage/filter/backoff/due tests: PASS");
