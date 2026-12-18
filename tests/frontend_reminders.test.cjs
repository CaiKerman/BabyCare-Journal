// Execute the reminder helpers from the actual browser source, without a DOM runtime.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("babycare/static/app.js", "utf8");
const start = source.indexOf("// Reminder helpers");
const end = source.indexOf("// End reminder helpers.");
assert.ok(start > 0 && end > start, "reminder helper markers not found");
const c = vm.createContext({});
vm.runInContext(source.slice(start, end), c);

const mem = new Map();
const storage = {
  getItem: k => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => mem.set(k, String(v)),
  removeItem: k => mem.delete(k),
};
assert.equal(c.voiceOn(storage), false);
storage.setItem("babycare.voice.v1", "on");
assert.equal(c.voiceOn(storage), true);
storage.setItem("babycare.voice.v1", "off");
assert.equal(c.voiceOn(storage), false);

assert.equal(c.fmtDose(1), "1");
assert.equal(c.fmtDose(1.5), "1.5");
assert.equal(c.fmtDose(1.0), "1");
assert.equal(c.fmtDose("2"), "2");

assert.equal(c.reminderState({ state: "pending" }), true);
assert.equal(c.reminderState({ state: "snoozed" }), true);
assert.equal(c.reminderState({ state: "expired" }), false);
assert.equal(c.reminderState({ state: "acked" }), false);

const at = Date.parse("2026-12-17T08:10:00+08:00");
const item = (over = {}) => ({ id: "j1", due_at: "2026-12-17T00:00:00+00:00", state: "pending", due: true, ...over });
const now = Date.parse("2026-12-17T00:10:00Z");
assert.equal(c.reminderDue([item()], now).length, 1);
assert.equal(c.reminderDue([item({ due: false })], now).length, 0);
assert.equal(c.reminderDue([item({ state: "expired" })], now).length, 0);
assert.equal(c.reminderDue([item({ due_at: "2026-12-17T01:00:00+00:00" })], now).length, 0);
assert.equal(c.reminderDue([item({ state: "snoozed" })], now).length, 1);

const me = { user: { id: "u1", role: "caregiver" } };
const admin = { user: { id: "u2", role: "admin" } };
assert.equal(c.reminderVoiceAllowed(item({ assignee: { id: "u1" } }), me), true);
assert.equal(c.reminderVoiceAllowed(item({ assignee: { id: "u2" } }), me), false);
assert.equal(c.reminderVoiceAllowed(item({ assignee: null }), me), false);
assert.equal(c.reminderVoiceAllowed(item({ assignee: null }), admin), true);

assert.equal(c.reminderTag(item()), "j1:2026-12-17T00:00:00+00:00:pending");
assert.notEqual(c.reminderTag(item()), c.reminderTag(item({ state: "snoozed" })));
const text = c.reminderText(item({ title: "维生素 D（AD）", dose: 1, unit: "颗", time_local: "08:00" }));
assert.ok(text.includes("维生素 D（AD）") && text.includes("1颗") && text.includes("08:00"), text);

console.log("Frontend reminder due/voice/dedup/text tests: PASS");
