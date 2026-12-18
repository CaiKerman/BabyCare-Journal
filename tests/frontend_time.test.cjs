// Execute date helpers from the actual browser source, without a DOM runtime.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("babycare/static/app.js", "utf8");
const section = source.slice(source.indexOf("function tz()"), source.indexOf("function today()"));
const c = vm.createContext({state:{me:{household:{timezone:"Asia/Shanghai"}},dash:null},Intl,Date,crypto:require("node:crypto").webcrypto});
vm.runInContext(section,c);
assert.equal(vm.runInContext('localToISO("2024-12-31T23:30")',c),"2024-12-31T23:30:00+08:00");
assert.equal(vm.runInContext('isoAt("2024-01-01T16:00:00Z")',c),"2024-01-02T00:00:00+08:00");
assert.match(vm.runInContext('newKey()',c),/^[a-f0-9]{48}$/);
vm.runInContext('state.me.household.timezone="America/New_York"',c);
assert.equal(vm.runInContext('localToISO("2024-03-10T03:00")',c),"2024-03-10T03:00:00-04:00");
assert.throws(()=>vm.runInContext('localToISO("2024-03-10T02:30")',c),/不存在/);
assert.throws(()=>vm.runInContext('localToISO("2024-11-03T01:30")',c),/歧义/);
console.log("Frontend timezone/offset/DST/secure key helper tests: PASS");
