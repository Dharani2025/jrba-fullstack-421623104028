const test = require("node:test"), assert = require("node:assert");
const q = require("../static/quote.js");

test("formatRupee shows rupees with thousands separator", () => {
  assert.strictEqual(q.formatRupee(250), "Rs 250");
  assert.strictEqual(q.formatRupee(1200), "Rs 1,200");
});
test("evening rate starts exactly at 6 PM", () => {
  assert.strictEqual(q.isPeak(17), false);
  assert.strictEqual(q.isPeak(18), true);
  assert.strictEqual(q.isPeak(21), true);
});
test("sumLines adds the server prices", () => {
  assert.strictEqual(q.sumLines([{ price: 800 }, { price: 1200 }]), 2000);
  assert.strictEqual(q.sumLines([]), 0);
});
test("canAdd enforces the 4 hour limit and ignores repeats", () => {
  assert.strictEqual(q.canAdd(new Set([6, 7, 8]), 9), true);
  assert.strictEqual(q.canAdd(new Set([6, 7, 8, 9]), 10), false);
  assert.strictEqual(q.canAdd(new Set([6]), 6), false);
});
test("describeLine marks evening hours", () => {
  assert.strictEqual(q.describeLine({ label: "6 PM - 7 PM", price: 1200, peak: true }), "6 PM - 7 PM: Rs 1,200 (evening rate)");
  assert.strictEqual(q.describeLine({ label: "5 PM - 6 PM", price: 800, peak: false }), "5 PM - 6 PM: Rs 800");
});
