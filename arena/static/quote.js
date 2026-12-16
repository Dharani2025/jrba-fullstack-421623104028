// Browser-side helpers for the quote box. Prices come from the server; nothing is calculated here
// except display text and the 4-hour pick limit.
(function (root) {
  const PEAK_START = 18, MAX_HOURS = 4;
  const formatRupee = n => "Rs " + Number(n).toLocaleString("en-IN");
  const isPeak = h => h >= PEAK_START;
  const sumLines = lines => lines.reduce((s, l) => s + l.price, 0);
  const canAdd = (picked, h) => !picked.has(h) && picked.size < MAX_HOURS;
  const describeLine = l => `${l.label}: ${formatRupee(l.price)}${l.peak ? " (evening rate)" : ""}`;
  const api = { PEAK_START, MAX_HOURS, formatRupee, isPeak, sumLines, canAdd, describeLine };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.ArenaQuote = api;
})(this);
