"use strict";
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), tip = $("#tip");
let page = "", growwPages = {}, meta = null;

// The switch at the top. Everything on a page belongs to the side picked there.
const MARKETS = {
  stocks: { one: "stock", many: "stocks", One: "Stock", Many: "Stocks", unit: "share", units: "shares", sign: "₹", locale: "en-IN", index: "Nifty 500", fair: "fair price", Fair: "Fair price",
    group: "Sector", groups: "All sectors", year: 252, file: "",
    placeholder: "Type a stock name, such as Infosys", none: "No NSE stock found with that name.",
    ask: "Type a condition, such as: weekly RSI above 40 for 6 months and P/E below 30",
    tryThese: "Try RSI, P/E, ROE, debt, profit, sales, dividend, market cap, sector, price change, or our score. For example: “weekly RSI below 40 and ROE above 15”.",
    examples: ["Stocks whose RSI stayed above 40 for the last 3 months", "Companies in profit in 1st quarter of this year", "Companies increasing their profit each year",
      "Undervalued IT stocks with ROE above 15", "Debt free companies with P/E below 25", "Top 10 stocks by dividend yield"] },
  crypto: { one: "coin", many: "coins", One: "Coin", Many: "Coins", unit: "coin", units: "coins", sign: "$", locale: "en-US", index: "Bitcoin", fair: "usual price", Fair: "Usual price",
    group: "Size", groups: "All sizes", year: 365, file: "crypto-",
    placeholder: "Type a coin name, such as Bitcoin", none: "Not one of the 200 largest coins we follow.",
    ask: "Type a condition, such as: weekly RSI above 40 for 3 months and market cap above $1 billion",
    tryThese: "Try RSI, price, market cap, 24-hour volume, price change, distance from the all-time high, usual price, or our score. For example: “weekly RSI below 40 and market cap above $1 billion”.",
    examples: ["Coins whose RSI stayed above 40 for the last 3 months", "Large coins near their all-time low RSI", "Coins down 80% from their all-time high",
      "Weekly RSI below 35 and market cap above $1 billion", "Coins up more than 50% in 3 months", "Top 10 coins by volume"] }
};
const kept = (key, options, fallback) => { try { const v = localStorage.getItem(key); return Object.hasOwn(options, v) ? v : fallback; } catch { return fallback; } };  // storage can be off
const keep = (key, v) => { try { localStorage.setItem(key, v); } catch { /* then the choice lasts until the page closes */ } };
let market = kept("market", MARKETS, "stocks"), M = MARKETS[market];
const histories = { stocks: [], crypto: [] };

// --- helpers ---------------------------------------------------------------

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(k => k != null && k !== false));
  return el;
}
function s(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
  el.append(...kids.filter(k => k != null));
  return el;
}
// Everything is read from files that are rebuilt once a day. There is no server behind these pages.
const files = new Map();
function load(path) {
  if (!files.has(path)) files.set(path, fetch(`data/${path}?v=${meta ? Math.round(meta.updated) : Date.now()}`).then(r => {
    if (r.status === 404) throw Object.assign(new Error("Not found"), { missing: true });
    if (!r.ok) throw new Error();
    return r.json();
  }).catch(e => { files.delete(path); throw e.missing ? e : new Error("The data could not be read. Check your internet connection and reload the page."); }));
  if (files.size > 40) files.delete(files.keys().next().value);
  return files.get(path);
}
const forSymbol = (folder, symbol) => load(`${folder}/${encodeURIComponent(symbol.replaceAll("&", "_"))}.json`).catch(e => {
  throw e.missing ? new Error(`There is no page for ${symbol} here. ${isCoin() ? "The 200 largest coins are covered." : "Every NSE stock with enough price history is covered, but BSE-only stocks are not."}`) : e;
});
const running = steps => { let at = 0; return steps.map(n => at += n); };  // days are stored as the gaps between them
const allLows = async () => {
  const d = await load(`${market}/lows-${frame}.json`);
  if (!onlyNifty()) return { ...d, short: d.short.map(x => x[0]) };
  return { ...d, rows: d.rows.filter(r => r.nifty), short: d.short.filter(x => x[1]).map(x => x[0]) };
};
const rsiOf = async symbol => { const d = await forSymbol("rsi/" + frame, symbol); return { ...d, days: running(d.days) }; };
async function findNames(q) {
  q = q.toLowerCase();
  const rank = ([, code, name]) => { code = code.toLowerCase(); name = name.toLowerCase();
    return [code === q, name === q, code.startsWith(q), name.startsWith(q), (" " + name).includes(" " + q), code.includes(q) || name.includes(q)].indexOf(true); };
  return (await load(market + "/names.json")).map(x => [rank(x), x]).filter(x => x[0] >= 0).sort((a, b) => a[0] - b[0]).slice(0, 7)
    .map(([, [symbol, code, name]]) => ({ symbol, code, name }));
}
// Questions are read by the same Python code as in the app on a computer, run inside the browser.
let worker = null, asks = 0;
const waiting = new Map();
function work(kind, details) {
  if (!worker) {
    worker = new Worker("worker.js", { type: "module" });
    worker.onmessage = ({ data: d }) => { const w = waiting.get(d.id); waiting.delete(d.id); if (w) d.error ? w[1](new Error(d.error)) : w[0](d.result); };
    worker.onerror = () => { for (const w of waiting.values()) w[1](new Error("This part could not start in this browser. Try an up-to-date Chrome, Edge, Safari or Firefox.")); waiting.clear(); worker = null; };
  }
  return new Promise((yes, no) => { const id = ++asks; waiting.set(id, [yes, no]); worker.postMessage({ id, kind, market, version: Math.round(meta.updated), ...details }); });
}
const ask = q => work("ask", { q, frame, nifty: onlyNifty() });

// Dummy trades live only in this browser. Each change reads them afresh, so that two open tabs cannot undo each other.
const NO_ROOM = "This browser does not allow saving, so trades cannot be kept. Private windows often do this.";
function savedTrades() {
  let raw;
  try { raw = localStorage.getItem("trades"); } catch { throw new Error(NO_ROOM); }
  try { const all = JSON.parse(raw || "[]"); if (Array.isArray(all)) return all; } catch { /* reported below */ }
  throw new Error("The trades saved in this browser could not be read.");
}
let turn = Promise.resolve();
function tradeWork(action, body = {}) {
  const side = market;
  const run = async () => {
    const all = savedTrades(), { trades, ...result } = await work("trade", { market: side, action, body, trades: all, amount: amountFor(side) });
    if (trades) try { localStorage.setItem("trades", JSON.stringify(trades)); } catch { throw new Error(NO_ROOM); }
    return result;
  };
  const next = turn.then(() => navigator.locks ? navigator.locks.request("trades", run) : run());
  turn = next.catch(() => {});
  return next;
}
const amountFor = side => { try { const n = +localStorage.getItem("amount-" + side); if (n > 0) return n; } catch { /* the usual amount */ } return side === "crypto" ? 100 : 10000; };
const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dollars = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const tiny = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 4, maximumFractionDigits: 14, roundingPriority: "lessPrecision" });
const compact = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 4 });
const big = v => { const [n, name] = [[1e12, " trillion"], [1e9, " billion"], [1e6, " million"]].find(([n]) => v >= n) || [1, ""]; return compact.format(v / n) + name; };
const isCoin = () => market === "crypto";
// Coins can cost a fraction of a cent, so small prices show four figures that matter.
const price = v => v == null ? "–" : isCoin() ? "$" + (Math.abs(v) >= 1000 ? dollars : Math.abs(v) >= 1 || !v ? cents : tiny).format(v) : "₹" + (Math.abs(v) >= 1000 ? inr : inr2).format(v);
const axis = v => isCoin() ? "$" + new Intl.NumberFormat("en-US", { maximumSignificantDigits: 3 }).format(v) : "₹" + inr.format(v);
const plain = v => isCoin() ? v >= 1 ? v.toFixed(2) : String(+v.toPrecision(6)) : v.toFixed(2);  // for spreadsheets
const amountOf = n => isCoin() ? n.toLocaleString("en-US", { maximumFractionDigits: n >= 1000 ? 0 : 8 }) : inr2.format(n).replace(/\.00$/, "");
const one = v => v == null ? "–" : v.toFixed(1);
const pct = (v, plus = true) => v == null ? "–" : (plus && v > 0 ? "+" : v < 0 ? "−" : "") + (Math.abs(v) >= 100 ? inr.format(Math.abs(v)) : Math.abs(v).toFixed(1)) + "%";
const crore = v => v != null && isCoin() ? "$" + big(v * 1e7) : v == null ? "–" : (v < 0 ? "−" : "") + "₹" + inr.format(Math.abs(v)) + " cr";
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const date = iso => { const [y, m, d] = iso.split("-"); return `${+d} ${MONTHS[m - 1]} ${y}`; };
const isoDay = n => new Date(n * 864e5).toISOString().slice(0, 10);
const clock = t => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const band = v => v >= 75 ? ["Strong", "good"] : v >= 60 ? ["Good", "good"] : v >= 45 ? ["Average", "warn"] : v >= 30 ? ["Weak", "bad"] : ["Poor", "bad"];
const scoreTag = v => v == null ? "–" : h("span", { class: "tag " + band(v)[1], title: band(v)[0] }, `${v} ${band(v)[0]}`);
// A stock's name opens it in Groww's terminal, and a coin's its CoinMarketCap page. The small link under it opens our own page for it.
const outside = r => isCoin() ? r.link : growwPages[r.code] && `https://groww.in/charts/stocks/${growwPages[r.code]}?exchange=NSE`;
const nameLink = (r, own) => outside(r) ? h("a", { href: outside(r), target: "_blank", rel: "noopener noreferrer", title: isCoin() ? "Open on CoinMarketCap" : "Open in Groww terminal" }, r.name) : h("a", { href: own }, r.name);
const who = (r, path = "stock", label = "Analysis") => {
  const own = `#/${path}/` + encodeURIComponent(r.symbol);
  return h("td", { class: "who" }, nameLink(r, own), h("span", {}, r.code, " · ", h("a", { href: own, "aria-label": `${label} for ${r.name}` }, label)));
};
const failed = e => h("p", { class: "note bad", role: "alert" }, e.message);

function showTip(x, y, ...kids) {
  tip.replaceChildren(...kids);
  tip.hidden = false;
  const w = tip.offsetWidth, ht = tip.offsetHeight;
  tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, x + 14)) + "px";
  tip.style.top = (y - ht - 12 < 8 ? y + 16 : y - ht - 12) + "px";
}
const hideTip = () => { tip.hidden = true; };

function saveCsv(name, rows) {
  const field = v => { const x = v == null ? "" : String(v); return /[",\r\n]/.test(x) ? `"${x.replaceAll('"', '""')}"` : x; };
  // The mark at the start makes Excel read the file as UTF-8.
  const url = URL.createObjectURL(new Blob(["\ufeff" + rows.map(r => r.map(field).join(",") + "\r\n").join("")], { type: "text/csv" }));
  const a = h("a", { href: url, download: name + ".csv" });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
// The date on this computer, written so that files sort by day.
const today = () => { const d = new Date(), two = n => String(n).padStart(2, "0"); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };

// The RSI timeframe picked on any page is used on all of them, and kept for next time.
const FRAMES = {
  daily: { name: "Daily", now: "today", at: "now", low: "Low was on", unit: "Day", short: "1 year", per: "days", close: "each day" },
  weekly: { name: "Weekly", now: "this week", at: "this week", moves: "This week's value moves until the week ends.", low: "Low, week ending", unit: "Week ending", year: 52, short: "2 years", per: "weeks", close: "each week end" },
  monthly: { name: "Monthly", now: "this month", at: "this month", moves: "This month's value moves until the month ends.", low: "Low was in", unit: "Month", year: 12, short: "3 years", per: "months", close: "each month end" }
};
let frame = kept("frame", FRAMES, "monthly");
const frameButtons = changed => h("div", { class: "ranges", role: "group", "aria-label": "RSI timeframe" }, Object.entries(FRAMES).map(([key, f]) =>
  h("button", { type: "button", "aria-pressed": String(key === frame), onclick: e => {
    if (key === frame) return;
    frame = key;
    keep("frame", key);
    for (const b of e.target.parentNode.children) b.setAttribute("aria-pressed", String(b === e.target));
    changed();
  } }, f.name)));
// Which stocks the lists cover. The search box always covers all of them.
const SCOPES = { nifty: "Nifty 500", all: "All NSE" };
let scope = kept("scope", SCOPES, "nifty");
const onlyNifty = () => !isCoin() && scope === "nifty";
const scopeButtons = changed => isCoin() ? null : h("div", { class: "ranges", role: "group", "aria-label": "Which stocks" }, Object.entries(SCOPES).map(([key, name]) =>
  h("button", { type: "button", "aria-pressed": String(key === scope), onclick: e => {
    if (key === scope) return;
    scope = key;
    keep("scope", key);
    for (const b of e.target.parentNode.children) b.setAttribute("aria-pressed", String(b === e.target));
    changed();
  } }, name)));
const barDate = (iso, f) => f === "monthly" ? month(iso) : date(iso);  // the day itself, the week's last day, or the month

const month = iso => `${MONTHS[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;

// --- page 1: RSI lows ------------------------------------------------------

function track(r) {
  const x = v => 6 + v * 1.38;
  return s("svg", { class: "track", viewBox: "0 0 150 26", role: "img", "aria-label": `RSI ${one(r.rsi)}, all-time low ${one(r.record)}` },
    s("line", { class: "base", x1: x(0), x2: x(100), y1: 13, y2: 13 }),
    s("line", { class: "gap", x1: x(r.record), x2: x(r.rsi), y1: 13, y2: 13 }),
    s("line", { class: "low", x1: x(r.record), x2: x(r.record), y1: 5, y2: 21 }),
    s("circle", { class: "now", cx: x(r.rsi), cy: 13, r: 6 }));
}
const lowsView = { text: "", sector: "", only: "all", sort: "gap", dir: 1, show: 50 };

async function lowsPage() {
  const data = await allLows(), F = FRAMES[data.frame];
  const near = data.rows.filter(r => r.stage !== "normal");
  const v = lowsView, box = h("div", {});
  const cols = [
    ["name", M.One], ["rsi", `${F.name} RSI now`, "r"], ["record", "All-time low RSI", "r"], ["", "Low and now, 0 to 100", "opt"],
    ["gap", "Points above low", "r"], ["record_date", F.low], ["record_price", "Price then", "r opt"], ["price", "Price now", "r"], ["score", "Score before news", "r"]];
  function matching() {
    const q = v.text.toLowerCase();
    const rows = data.rows.filter(r => (!q || (r.name + " " + r.code).toLowerCase().includes(q)) && (!v.sector || r.sector === v.sector)
      && (v.only === "all" || (v.only === "near" ? r.stage !== "normal" : r.rsi < +v.only)));
    return rows.sort((a, b) => {
      const x = a[v.sort], y = b[v.sort];
      if (x == null || y == null) return (x == null) - (y == null);
      return v.dir * (typeof x === "string" ? x.localeCompare(y) : x - y);
    });
  }
  // Every matching row, not only those on screen, with prices as plain numbers so that sheets can add them up.
  const download = () => saveCsv(`${today()}-${M.file}${data.frame}`, [cols.map(c => c[1]), ...matching().map(r => [
    `${r.name} (${r.code})`, one(r.rsi), one(r.record), `${one(r.record)} to ${one(r.rsi)}`,
    r.stage === "new_low" ? "New low" : r.stage === "near" ? `${one(r.gap)} close` : one(r.gap),
    barDate(r.record_date, data.frame) + (r.suspect ? " *" : ""), plain(r.record_price), plain(r.price),
    r.score == null ? "" : `${r.score} ${band(r.score)[0]}`])]);
  function draw() {
    const rows = matching();
    const shown = rows.slice(0, v.show);
    box.replaceChildren(...[
      rows.length ? h("div", { class: "scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, cols.map(([k, name, c]) => h("th", { class: c, scope: "col", "aria-sort": k && v.sort === k ? (v.dir > 0 ? "ascending" : "descending") : null },
          k ? h("button", { onclick: () => { v.dir = v.sort === k ? -v.dir : k === "score" ? -1 : 1; v.sort = k; draw(); } }, name, v.sort === k ? (v.dir > 0 ? " ↑" : " ↓") : "") : name)), buyHead())),
        h("tbody", {}, shown.map(r => h("tr", {},
          who(r, "lows", "RSI history"),
          h("td", { class: "r" }, h("strong", {}, one(r.rsi))),
          h("td", { class: "r" }, one(r.record)),
          h("td", { class: "opt" }, track(r)),
          h("td", { class: "r" }, r.stage === "new_low" ? h("span", { class: "tag bad" }, "New low") : r.stage === "near" ? h("span", { class: "tag warn" }, `${one(r.gap)} close`) : one(r.gap)),
          h("td", {}, h("span", { class: "num nowrap" }, barDate(r.record_date, data.frame)), r.suspect ? h("span", { class: "soft small", title: "A large one-day price fall came just before this low. Open the stock to see it." }, " *") : null),
          h("td", { class: "r opt" }, price(r.record_price)),
          h("td", { class: "r" }, price(r.price)),
          h("td", { class: "r" }, scoreTag(r.score)), h("td", { class: "r" }, buyButton(r))))))) :
        h("p", { class: "pad soft" }, v.only === "near" ? `No ${M.one} is within ${data.near_points} points of its all-time low RSI right now.` : `No ${M.many} match these filters.`),
      rows.length > shown.length ? h("div", { class: "more" }, h("button", { onclick: () => { v.show += 100; draw(); } }, "Show more")) : null].filter(Boolean));
    $("#count").textContent = `${rows.length} ${M.many}`;
    $("#csv").disabled = !rows.length;
  }
  const sectors = [...new Set(data.rows.map(r => r.sector))].sort();
  const pick = (name, options, key) => h("select", { "aria-label": name, onchange: e => { v[key] = e.target.value; v.show = 50; draw(); } },
    options.map(([val, label]) => h("option", { value: val, selected: v[key] === val }, label)));
  const view = [
    h("div", { class: "head" }, h("div", {}, h("h1", {}, `${F.name} RSI all-time lows`),
      h("p", {}, `The lowest ${data.frame} RSI each ${M.one} has ever had, and how close it is ${F.at}. ${F.moves || ""} Closing prices from ${date(data.as_of)}.`))),
    h("p", { class: "note" + (near.length ? " warn" : "") }, near.length
      ? [h("strong", {}, near.length === 1 ? `1 ${M.one} is` : `${near.length} ${M.many} are`), ` within ${data.near_points} points of an all-time low ${data.frame} RSI: `,
        near.slice(0, 8).map((r, i) => [i ? ", " : "", h("a", { href: "#/lows/" + encodeURIComponent(r.symbol) }, r.name)]), near.length > 8 ? " and more." : "."]
      : `No ${M.one} is within ${data.near_points} points of its all-time low ${data.frame} RSI right now.`),
    h("section", { class: "panel" },
      h("div", { class: "filters" }, frameButtons(async () => { v.show = 50; await route(true); $(".ranges [aria-pressed=true]")?.focus(); }),
        scopeButtons(async () => { v.show = 50; await route(true); $("[aria-label='Which stocks'] [aria-pressed=true]")?.focus(); }),
        h("input", { type: "search", placeholder: `Search a ${M.one}`, "aria-label": `Search a ${M.one}`, value: v.text, oninput: e => { v.text = e.target.value; v.show = 50; draw(); } }),
        pick("Show", [["all", `All ${M.many}`], ["near", "Close to all-time low"], ["40", "RSI below 40"], ["30", "RSI below 30"]], "only"),
        pick(M.group, [["", M.groups], ...sectors.map(x => [x, x])], "sector"),
        h("span", { class: "count", id: "count" }),
        h("button", { id: "csv", onclick: download }, "Download CSV")), box),
    h("p", { class: "soft small" }, h("span", { class: "key" }, h("i", { class: "lowkey" }), "All-time low"), h("span", { class: "key" }, h("i"), "Now"),
      isCoin() ? "" : "* A large one-day price fall came just before this low, so check it.",
      isCoin() ? `The ${data.rows.length + data.short.length} largest coins that trade enough, without stablecoins and copies of other coins.${data.short.length ? ` ${data.short.length} of them have under about ${F.short} of prices, too few for a ${data.frame} low, but you can still open them in Coin analysis.` : ""}${data.left_out.length ? ` Left out because the free prices round them too much to be right: ${data.left_out.join(", ")}.` : ""}`
        : [data.short.length > 40 ? ` ${data.short.length} more have under about ${F.short} of usable prices, too few for a ${data.frame} low. Search for them in Stock analysis.` : data.short.length ? ` Under about ${F.short} of prices, too few for a ${data.frame} low: ${data.short.join(", ")}.` : "",
          !onlyNifty() && meta.markets.stocks.quiet ? ` ${meta.markets.stocks.quiet} stocks that have not traded lately are left out.` : ""].join(""))];
  setTimeout(draw);
  return h("div", { class: "stack" }, view);
}

function lineChart({ days, values, height, format, record, marks, onHover, second, label }) {
  const W = 1000, L = 8, R = isCoin() && record == null ? 84 : 62, T = 12, B = 24;
  const pts = values.map((v, i) => [i, v]).filter(p => p[1] != null);
  const every = second ? [0, ...values, ...second] : pts.map(p => p[1]);  // a second line comes with a zero line
  let lo = Math.min(...every), hi = Math.max(...every);
  if (record != null) { lo = 0; hi = 100; } else { const pad = (hi - lo) * .06 || 1; lo = second ? lo - pad : Math.max(0, lo - pad); hi += pad; }
  const root = h("div", { class: "chart" });
  function draw() {
    const w = root.clientWidth || W, n = values.length;
    const x = i => L + (w - L - R) * (n < 2 ? 0 : i / (n - 1)), y = v => T + (height - T - B) * (1 - (v - lo) / (hi - lo));
    const step = record != null ? 25 : (() => { const raw = (hi - lo) / 4, p = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 5, 10].map(k => k * p).find(k => k >= raw); })();
    const svg = s("svg", { viewBox: `0 0 ${w} ${height}`, height, role: "img", "aria-label": label || (record != null ? "RSI over time" : `${M.unit === "coin" ? "Coin" : "Share"} price over time`) });
    for (let t = Math.ceil(lo / step) * step; t <= hi; t += step)
      svg.append(s("line", { class: "grid", x1: L, x2: w - R, y1: y(t), y2: y(t) }), s("text", { x: w - R + 8, y: y(t) + 4 }, format(t)));
    const ticks = Math.max(2, Math.min(7, Math.floor(w / 130)));
    for (let k = 0; k <= ticks; k++) {
      const i = Math.round((n - 1) * k / ticks), iso = isoDay(days[i]);
      svg.append(s("text", { x: x(i), y: height - 5, "text-anchor": k === 0 ? "start" : k === ticks ? "end" : "middle" }, days[n - 1] - days[0] > 1500 ? iso.slice(0, 4) : days[n - 1] - days[0] < 150 ? `${+iso.slice(8)} ${MONTHS[+iso.slice(5, 7) - 1]}` : `${MONTHS[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`));
    }
    if (second) svg.append(s("line", { class: "zero", x1: L, x2: w - R, y1: y(0), y2: y(0) }),
      s("path", { class: "line second", d: "M" + second.map((v, i) => x(i).toFixed(1) + " " + y(v).toFixed(1)).join("L") }));
    svg.append(s("path", { class: "line", d: "M" + pts.map(p => x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("L") }));
    if (record != null) svg.append(s("line", { class: "rec", x1: L, x2: w - R, y1: y(record), y2: y(record) }),
      s("text", { class: "rec-label", x: L + 4, y: y(record) + (record < 9 ? -7 : 16) }, `All-time low ${one(record)}`));
    for (const i of marks || []) svg.append(s("circle", { class: "mark", cx: x(i), cy: y(values[i]), r: 5 }));
    const hair = s("line", { class: "hair", y1: T, y2: height - B, visibility: "hidden" }), dot = s("circle", { class: "dot", r: 5, visibility: "hidden" });
    svg.append(hair, dot);
    root.point = i => {
      const on = i != null && values[i] != null;
      for (const el of [hair, dot]) el.setAttribute("visibility", on ? "visible" : "hidden");
      if (on) { hair.setAttribute("x1", x(i)); hair.setAttribute("x2", x(i)); dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(values[i])); }
    };
    svg.addEventListener("pointermove", e => {
      const b = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.round((e.clientX - b.left - L) / (w - L - R) * (n - 1))));
      onHover(i, e);
    });
    svg.addEventListener("pointerleave", () => onHover(null));
    root.replaceChildren(svg);
  }
  root.draw = draw;
  new ResizeObserver(draw).observe(root);
  return root;
}

async function lowsDetail(symbol) {
  const d = await rsiOf(symbol), r = d.record, F = FRAMES[d.frame], when = day => barDate(isoDay(day), d.frame);
  const charts = h("div", {});
  const spans = [["1Y", 1], ["3Y", 3], ["5Y", 5], ["10Y", 10], ["All", 1e9]].map(([name, years]) => [name, years * (F.year || M.year)])
    .filter(([name, n]) => name === "All" || (n >= 36 && d.days.length > n));
  const buttons = spans.map(([name, n]) => h("button", { "aria-pressed": "false", onclick: () => show(name, n) }, name));
  function show(name, n) {
    buttons.forEach(b => b.setAttribute("aria-pressed", b.textContent === name));
    const from = Math.max(0, d.days.length - n), cut = a => a.slice(from), days = cut(d.days), closes = cut(d.closes), values = cut(d.rsi);
    const hover = (i, e) => {
      a.point(i); b.point(i);
      if (i == null) return hideTip();
      showTip(e.clientX, e.clientY, h("div", { class: "soft" }, when(days[i])),
        h("div", {}, h("b", {}, one(values[i])), " RSI"), h("div", {}, h("b", {}, price(closes[i])), " price"));
    };
    const a = lineChart({ days, values, height: 220, format: v => v.toFixed(0), record: r ? r.record : d.lows.length ? d.lows[0].rsi : 0, marks: d.lows.map(l => l.i - from).filter(i => i >= 0), onHover: hover });
    const b = lineChart({ days, values: closes, height: 200, format: axis, onHover: hover });
    charts.replaceChildren(h("h3", {}, `${F.name} RSI (14 ${F.per})`), a, h("h3", { style: "margin-top:16px" }, `${isCoin() ? "Price" : "Share price"} at ${F.close}`), b);
  }
  const on = { daily: "on", weekly: "in the week to", monthly: "in" }[d.frame];
  const after = v => h("td", { class: "r" }, v == null ? "–" : pct(v));
  const flagged = d.lows.filter(l => l.suspect);
  setTimeout(() => show(...spans[spans.length - 1]));
  return h("div", { class: "stack" },
    h("div", { class: "head" }, h("div", {}, h("a", { href: "#/lows" }, `All ${M.many}`), h("h1", { style: "margin-top:8px" }, d.name),
      r ? h("p", {}, r.stage === "new_low" ? `${F.name} RSI is ${one(r.rsi)}, a new all-time low. The old one was ${one(r.previous_record)}, ${on} ${when(r.previous_record_day)}.`
        : `${F.name} RSI is ${one(r.rsi)}, which is ${one(r.gap)} points above its all-time low of ${one(r.record)}, ${on} ${when(r.record_day)}.`)
        : h("p", {}, `This ${M.one} needs about ${F.short} of clean prices before a lowest ${d.frame} RSI means anything.`)),
      h("a", { class: "button", href: "#/stock/" + encodeURIComponent(symbol) }, "Full analysis")),
    h("section", { class: "panel pad" }, h("div", { class: "partline" }, frameButtons(() => route(true)), h("span", { class: "soft small" }, "Red dots are the lows listed below."), h("div", { class: "ranges", role: "group", "aria-label": "Time range" }, buttons)), charts),
    d.lows.length ? h("section", { class: "panel" }, h("div", { class: "read" }, h("h2", {}, "Deepest RSI lows and what happened next"), h("p", { class: "soft small" }, (isCoin() ? "Price" : "Share price") + " change after each low. Past moves do not predict the next one.")),
      h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, [F.unit, "RSI", "Price", "1 month later", "3 months later", "6 months later", "1 year later"].map((t, i) => h("th", { scope: "col", class: i ? "r" : null }, t)))),
        h("tbody", {}, d.lows.map(l => h("tr", {}, h("td", { class: "num nowrap" }, barDate(l.date, d.frame), l.suspect ? " *" : ""), h("td", { class: "r" }, h("strong", {}, one(l.rsi))), h("td", { class: "r" }, price(l.price)),
          after(l.after.m1), after(l.after.m3), after(l.after.m6), after(l.after.y1))))))) : null,
    flagged.length ? h("p", { class: "soft small" }, "* The price fell ", flagged.map((l, i) => [i ? ", " : "", `${Math.abs(l.suspect.move).toFixed(0)}% on ${date(l.suspect.date)}`]),
      ". A fall that big in one day can be real, or it can be a bonus issue or a split-off that the free price data missed.") : null);
}

// --- page 2: find stocks ---------------------------------------------------

function cell(v, c) {
  if (c.unit === "list") return h("td", {}, v && v.length ? h("span", { class: "years num" }, v.map(([d, x]) => h("span", {}, inr.format(x), h("small", {}, c.key.endsWith("quarters") ? MONTHS[+d.slice(5, 7) - 1] + " " + d.slice(2, 4) : "FY" + d.slice(2, 4))))) : "–");
  if (c.unit === "date" || c.unit === "month") return h("td", { class: "r nowrap" }, v == null ? "–" : v === "now" ? "Still going" : c.unit === "month" ? month(v) : date(v));
  return h("td", { class: "r" }, v == null ? "–" : c.unit === "cr" ? crore(v) : c.unit === "%" ? pct(v, !/ROE|margin|yield/i.test(c.label)) : c.unit === "₹" ? price(v) : one(v));
}
function answer(d) {
  const out = [h("p", { class: "asked" }, d.question)];
  if (d.too_long) return h("section", { class: "turn" }, out, h("p", { class: "note warn" }, d.too_long));
  if (!d.columns.length && !d.total && !d.understood.length) {
    out.push(h("div", { class: "note warn" }, h("p", {}, h("strong", {}, "I could not turn that into a condition I can check.")),
      h("p", {}, M.tryThese)));
    return h("section", { class: "turn" }, out);
  }
  let shown = 25;
  const body = h("tbody", {}), more = h("div", { class: "more" });
  const fill = () => {
    body.replaceChildren(...d.rows.slice(0, shown).map(r => h("tr", {}, who(r), h("td", { class: "opt soft small" }, r.sector), d.columns.map((c, i) => cell(r.values[i], c)), h("td", { class: "r" }, price(r.price)), h("td", { class: "r" }, scoreTag(r.score)), h("td", { class: "r" }, buyButton(r)))));
    more.replaceChildren(h("button", { onclick: () => { shown += 100; fill(); } }, `Show more (${Math.max(0, d.rows.length - shown)} left)`));
    more.hidden = shown >= d.rows.length;
  };
  fill();
  const heading = d.ignored.length ? `${inr.format(d.total)} ${d.total === 1 ? `${M.one} matches` : `${M.many} match`} the part I understood` : d.total === 1 ? `1 ${M.one} matches` : `${inr.format(d.total)} ${M.many} match`;
  out.push(h("div", { class: "panel" },
    h("div", { class: "read" }, h("h2", {}, d.rows.length < d.total ? `Top ${d.rows.length} of ${inr.format(d.total)}` : heading),
      d.understood.length ? h("ul", {}, d.understood.map((g, i) => h("li", {}, i ? h("strong", {}, "or ") : null, g.join(", and ")))) : null,
      h("p", { class: "soft small", style: "margin-top:8px" }, `${d.sorted_by}. Checked ${inr.format(d.checked)} ${M.many}.`, d.unknown ? ` ${d.unknown} left out because the figures needed are missing.` : "")),
    d.ignored.length ? h("p", { class: "note warn", style: "border-radius:0" }, h("strong", {}, "Not used: "), d.ignored.map(w => `“${w}”`).join(", "), ". These results do not take that into account.") : null,
    d.rows.length ? [h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, M.One), h("th", { scope: "col", class: "opt" }, M.group), d.columns.map(c => h("th", { scope: "col", class: c.unit === "list" ? null : "r" }, c.label, c.unit === "list" ? " (₹ crore)" : "")), h("th", { scope: "col", class: "r" }, "Price"), h("th", { scope: "col", class: "r" }, "Score before news"), buyHead())), body)), more]
      : h("p", { class: "pad soft" }, `No ${M.one} meets all of these. `, d.hint || "Try loosening one of them.")));
  return h("section", { class: "turn" }, out);
}
function askPage() {
  const askHistory = histories[market], list = h("div", { class: "stack" }, askHistory.map(answer)), say = h("p", { role: "status" });
  const box = h("textarea", { rows: 1, "aria-label": "Your condition", placeholder: M.ask });
  const go = h("button", { class: "main", type: "submit" }, `Find ${M.many}`);
  async function send(q) {
    q = q.trim();
    if (!q) return box.focus();
    go.disabled = true; say.textContent = worker ? `Checking every ${M.one}…` : "Getting ready. The first question takes a few seconds…"; say.className = "soft";
    try {
      const d = await ask(q);
      askHistory.unshift(d);
      list.prepend(answer(d)); say.textContent = ""; box.value = "";
    } catch (e) { say.textContent = e.message; say.className = "error"; }
    go.disabled = false;
  }
  box.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(box.value); } });
  setTimeout(() => box.focus());
  return h("div", { class: "stack" },
    h("div", { class: "head" }, h("div", {}, h("h1", {}, `Find ${M.many}`), h("p", {}, "Say what you want in plain English and get the list. You can join conditions with “and” or “or”."),
      h("p", { class: "small" }, "“For 3 months” finds any 3 months in a row in the past year. “For the last 3 months” means right up to today."))),
    h("div", { class: "framepick" }, h("span", {}, "RSI timeframe"), frameButtons(() => { if (askHistory[0]?.uses_frame) send(askHistory[0].question); }),
      h("span", { class: "soft small" }, "Used when your condition doesn't name one. You can also type “daily RSI” or “weekly RSI”.")),
    isCoin() ? null : h("div", { class: "framepick" }, h("span", {}, "Look in"), scopeButtons(() => { if (askHistory[0]) send(askHistory[0].question); })),
    h("div", {}, h("form", { class: "panel askbox", onsubmit: e => { e.preventDefault(); send(box.value); } }, box, go),
      h("div", { class: "examples" }, M.examples.map(x => h("button", { type: "button", onclick: () => send(x) }, x)))), say, list);
}

// --- page 3: stock analysis ------------------------------------------------

function finder(open = r => { location.hash = "#/stock/" + encodeURIComponent(r.symbol); }) {
  const list = h("ul", { class: "options", id: "options", role: "listbox", hidden: true });
  let rows = [], at = -1, timer, ask = 0;
  const mark = () => [...list.children].forEach((li, i) => li.setAttribute("aria-selected", i === at));
  const input = h("input", { type: "text", role: "combobox", "aria-expanded": "false", "aria-controls": "options", "aria-label": `${M.One} name or symbol`, placeholder: M.placeholder, autocomplete: "off",
    oninput: () => { clearTimeout(timer); timer = setTimeout(look, 160); },
    onkeydown: e => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (rows.length) { at = (at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length; mark(); } }
      if (e.key === "Enter") { e.preventDefault(); if (rows.length) open(rows[Math.max(0, at)]); else look(true); }
      if (e.key === "Escape") hide();
    }, onblur: () => setTimeout(hide, 150) });
  const hide = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); };
  async function look(enter) {
    const q = input.value.trim(), mine = ++ask;
    if (q.length < 2) { rows = []; return hide(); }
    try { rows = await findNames(q); } catch { rows = []; }
    if (mine !== ask) return;
    at = -1;
    if (enter === true && rows.length) return open(rows[0]);
    list.replaceChildren(...(rows.length ? rows.map(r => h("li", { role: "option", onpointerdown: () => open(r) }, h("strong", {}, r.name), " ", h("span", { class: "soft small" }, r.symbol))) : [h("li", { class: "soft" }, M.none)]));
    list.hidden = false; input.setAttribute("aria-expanded", "true");
  }
  return h("div", { class: "search" }, input, list);
}
function bands(v) {
  const W = 340, x = n => n / 100 * W, cuts = [[0, 30, "Poor", "--bad"], [30, 45, "Weak", "--bad"], [45, 60, "Average", "--warn"], [60, 75, "Good", "--good"], [75, 100, "Strong", "--good"]];
  const svg = s("svg", { viewBox: `0 0 ${W} 46`, role: "img", "aria-label": `${v} out of 100` });
  for (const [a, b, name, c] of cuts) {
    const on = v >= a && (v < b || b === 100);
    svg.append(s("rect", { x: x(a) + 1, y: 14, width: x(b - a) - 2, height: 9, rx: 3, style: `fill:var(${c});opacity:${on ? 1 : .22}` }),
      s("text", { x: x((a + b) / 2), y: 40, "text-anchor": "middle", style: on ? "font-weight:650;fill:var(--ink)" : "" }, name));
  }
  svg.append(s("path", { d: `M${x(v) - 6} 2h12l-6 9z`, style: "fill:var(--ink)" }));
  return h("div", { class: "bands" }, svg);
}
function fairLine(d) {
  const f = d.fair, vals = [d.price, f.low, f.high], lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * .12 || hi * .1;
  const root = h("div", { class: "fairline" });
  const draw = () => {
    const w = Math.max(280, root.clientWidth), x = v => 8 + (w - 16) * (v - lo + pad) / (hi - lo + 2 * pad);
    const anchor = v => x(v) < 90 ? "start" : x(v) > w - 90 ? "end" : "middle";
    root.replaceChildren(s("svg", { viewBox: `0 0 ${w} 104`, height: 104, role: "img", "aria-label": `${M.Fair} ${price(f.price)}, estimates from ${price(f.low)} to ${price(f.high)}, price today ${price(d.price)}` },
      s("line", { x1: 8, x2: w - 8, y1: 52, y2: 52, style: "stroke:var(--line);stroke-width:2" }),
      s("line", { x1: x(f.low), x2: x(f.high), y1: 52, y2: 52, style: "stroke:var(--series);stroke-width:12;opacity:.28;stroke-linecap:round" }),
      s("circle", { cx: x(f.price), cy: 52, r: 8, style: "fill:var(--series);stroke:var(--surface);stroke-width:2" }),
      s("text", { x: x(f.price), y: 86, "text-anchor": anchor(f.price) }, `${M.Fair} ${price(f.price)}`),
      s("path", { d: `M${x(d.price) - 7} 28h14l-7 11z`, style: "fill:var(--ink)" }),
      s("line", { x1: x(d.price), x2: x(d.price), y1: 38, y2: 62, style: "stroke:var(--ink);stroke-width:2" }),
      s("text", { x: x(d.price), y: 18, "text-anchor": anchor(d.price), style: "font-weight:650" }, `Today ${price(d.price)}`)));
  };
  new ResizeObserver(draw).observe(root);
  return root;
}
function columns(title, points, label) {
  if (!points || points.length < 2) return null;
  const top = Math.max(...points.map(p => Math.abs(p[1])));
  return h("div", {}, h("h3", {}, title), h("div", { class: "columns" }, points.map(([d, v]) => h("div", {}, h("span", {}, inr.format(v / 1e7)), h("i", { class: v < 0 ? "neg" : null, style: `height:${Math.max(2, Math.abs(v) / top * 105)}px` }), h("span", { class: "soft" }, label(d))))));
}
const TONES = { good: ["Good", "good"], bad: ["Bad", "bad"], neutral: ["Neutral", ""] };

function analysisView(d) {
  const f = d.fair, sc = d.score, vt = { Undervalued: "good", Overvalued: "bad", "Fairly priced": "warn", "Below usual": "good", "Above usual": "bad", "Near usual": "warn" };
  const fy = x => "FY" + x.slice(2, 4), qt = x => MONTHS[+x.slice(5, 7) - 1] + " " + x.slice(2, 4);
  const part = p => h("section", { class: "panel pad" }, h("div", { class: "partline" }, h("h2", {}, p.name), h("span", { class: "num" }, h("strong", {}, Math.round(p.score)), h("span", { class: "soft small" }, ` / 100, counts for ${p.weight}%`))),
    p.checks.map(c => h("div", { class: "check" }, h("span", {}, c.label), h("strong", { class: "num" }, c.value), h("p", { class: "soft small" }, c.text), h("div", { class: "meter", title: `${c.score} out of 100` }, h("i", { style: `width:${c.score}%` })))));
  const [quality, paid, trend, newsPart] = sc.parts;
  const share = v => v == null ? null : `${big(v)} ${d.code}`;
  const figures = (isCoin() ? [["Size (market cap)", d.mcap_cr && crore(d.mcap_cr)], ["Rank by size", d.rank], ["Traded in 24 hours", d.volume_cr && crore(d.volume_cr)], ["Coins out now", share(d.supply)], ["Most there can be", d.supply && (share(d.max_supply) || "No limit")],
    ["Highest price ever", price(d.peak)], ["Below that high", pct(d.from_peak)]] : [["Company size", d.mcap_cr && crore(d.mcap_cr)], ["P/E", d.pe && one(d.pe)], ["P/B", d.pb && one(d.pb)], ["ROE", d.roe != null && pct(d.roe, false)], ["Profit margin", d.margin != null && pct(d.margin, false)],
    ["Dividend yield", d.dividend_yield != null && pct(d.dividend_yield, false)], ["Profit per share", d.eps && price(d.eps)]]).concat([["52-week high", price(d.high_52w)], ["52-week low", price(d.low_52w)], ["Price, 1 month", pct(d.ret_1m)], ["Price, 1 year", pct(d.ret_1y)],
    ["Daily RSI", d.rsi_d != null && one(d.rsi_d)], ["Weekly RSI", d.rsi_w != null && one(d.rsi_w)], ["Monthly RSI", d.rsi_m != null && one(d.rsi_m)]]).filter(x => x[1]);
  const n = d.news;
  return h("div", { class: "stack" },
    h("div", { class: "head" }, h("div", {}, h("h1", {}, d.name), h("p", {}, `${d.code}, ${d.sector}. ${price(d.price)} on ${date(d.as_of)}.`)),
      h("div", { class: "acts" }, h("a", { class: "button", href: "#/lows/" + encodeURIComponent(d.symbol) }, "RSI history"), buyButton(d, "main"))),
    h("section", { class: "panel verdict" },
      h("div", {}, h("h2", { class: "soft" }, "Overall score"), sc.score == null ? h("p", { style: "margin-top:10px" }, "Not enough data for a score.") :
        [h("div", { class: "score", style: "margin-top:8px" }, h("strong", {}, sc.score), h("span", { class: "soft" }, "out of 100")), bands(sc.score)],
        sc.score != null && d.news.score != null && d.list_score !== sc.score ? h("p", { class: "soft small", style: "margin-top:10px" }, `Includes recent news. Before news it is ${d.list_score}, which is what the lists show.`) : null,
        sc.score != null && sc.missing.length ? h("p", { class: "soft small", style: "margin-top:10px" }, `Not counted, no data found: ${sc.missing.join(", ").toLowerCase()}.`) : null),
      h("div", {}, h("h2", { class: "soft" }, isCoin() ? "Is it cheap for this coin?" : "Is the price fair?"), f.price ? [h("p", { style: "margin-top:10px;font-size:1.35rem;font-weight:700" }, h("span", { class: "tag " + vt[f.verdict], style: "font-size:1.1rem;padding:5px 14px" }, f.verdict)), fairLine(d),
        h("p", { class: "soft small" }, isCoin() ? "This compares today with the coin's own past prices. It cannot say what a coin is truly worth, and a coin that is dying also looks cheap." : `The shaded band shows our lowest and highest estimates. Trust in this estimate: ${f.trust}.`)] : h("p", { style: "margin-top:10px" }, f.why_not))),
    h("section", { class: "panel pad" }, h("div", { class: "partline" }, h("h2", {}, "In short")), h("ul", { style: "margin:0;padding-left:20px" }, d.summary.map(x => h("li", {}, x)))),
    h("div", { class: "two" },
      h("div", { class: "stack" }, quality.score == null ? null : part(quality), trend.score == null ? null : part(trend)),
      h("div", { class: "stack" }, paid.score == null ? null : part(paid),
        f.methods ? h("section", { class: "panel pad" }, h("h2", { style: "margin-bottom:8px" }, `How we got the ${M.fair}`), f.methods.map(m => h("div", { class: "check" }, h("span", {}, m.name), h("strong", { class: "num" }, price(m.price)), h("p", { class: "soft small" }, m.how, ` Counts for ${m.weight}%.`)))) : null)),
    d.profit_years && d.profit_years.length > 1 ? h("section", { class: "panel pad" }, h("h2", {}, "Sales and profit"), h("p", { class: "soft small", style: "margin-bottom:18px" }, "In ₹ crore. FY26 is the year that ended in March 2026 for most companies."),
      h("div", { class: "two" }, columns("Yearly profit", d.profit_years, fy), columns("Yearly sales", d.revenue_years, fy), columns("Quarterly profit", d.profit_quarters, qt))) : null,
    h("section", { class: "panel pad" }, h("div", { class: "partline" }, h("h2", {}, "News"), newsPart.score == null ? null : h("span", { class: "num" }, h("strong", {}, Math.round(newsPart.score)), h("span", { class: "soft small" }, ` / 100, counts for ${newsPart.weight}%`))),
      n.failed ? h("p", { class: "soft" }, "The news feed could not be reached, so news is not part of the score.") : !n.items.length ? h("p", { class: "soft" }, "No headlines in the last 30 days.") :
        [h("p", { class: "soft small" }, "Sorted by the words in each headline, so some may be misread."), n.items.slice(0, 12).map(i => h("div", { class: "newsitem" }, h("div", {}, h("a", { href: i.link, target: "_blank", rel: "noopener noreferrer" }, i.title), h("div", { class: "soft small" }, `${i.source}, ${date(new Date(i.when * 1000).toISOString().slice(0, 10))}`)), h("span", { class: "tag " + TONES[i.tone][1] }, TONES[i.tone][0])))]),
    h("section", { class: "panel pad" }, h("h2", { style: "margin-bottom:14px" }, "Key figures"), h("dl", { class: "figures", style: "margin:0" }, figures.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))))),
    h("p", { class: "soft small" }, `The score and ${M.fair} come from fixed rules applied to public figures. They are a starting point for your own research, not advice to buy or sell.`));
}
async function stockPage(symbol) {
  const top = h("div", {}, h("div", { class: "search-row", style: "margin-bottom:28px" }, finder()));
  if (!symbol) {
    setTimeout(() => $("input", top).focus());
    top.prepend(h("div", { class: "head" }, h("div", {}, h("h1", {}, `${M.One} analysis`), h("p", {}, `Pick a ${isCoin() ? "coin" : "company"} to get a score out of 100, a ${M.fair}, and the reasons behind both.`))));
    return top;
  }
  const spot = h("div", {}, h("p", { class: "soft" }, isCoin() ? "Reading prices and news…" : "Reading accounts, prices and news…"));
  top.append(spot);
  forSymbol("stock", symbol).then(d => spot.replaceChildren(analysisView(d))).catch(e => spot.replaceChildren(failed(e)));
  return top;
}

// --- page 4: dummy trades --------------------------------------------------

let toastTimer;
function toast(text, ...actions) {
  const box = $("#toast");
  clearTimeout(toastTimer);
  box.replaceChildren(h("span", {}, text), ...actions.map(([label, fn]) => h("button", { class: "text", onclick: async () => {
    box.hidden = true;
    try { await fn(); } catch (e) { toast(e.message); }
  } }, label)));
  box.hidden = false;
  toastTimer = setTimeout(() => { box.hidden = true; }, 9000);
}
const many = n => isCoin() ? amountOf(n) : `${amountOf(n)} ${n === 1 ? "share" : "shares"}`;
const change = (t, action, body = {}) => tradeWork(action, { ...body, id: t.id });
const buyHead = () => h("th", { scope: "col", class: "r" }, "Dummy buy");
// One click records a dummy buy at the last closing price.
const buyButton = (r, cls = "buy") => {
  const b = h("button", { class: cls, title: "Dummy buy. No real order is placed.", "aria-label": `Dummy buy ${r.name}`, onclick: async () => {
    b.disabled = true;
    if (!worker) toast("Getting ready. The first dummy buy takes a few seconds…");
    try {
      const { trade: t } = await tradeWork("buy", { symbol: r.symbol });
      toast(`Dummy buy: ${many(t.shares)} of ${t.name} at the last closing price, ${price(t.buy_price)}.`, ["Undo", async () => { await change(t, "remove"); toast(`Removed the dummy buy of ${t.name}.`); }], ["My trades", () => { location.hash = "#/trades"; }]);
    } catch (e) { toast(e.message); }
    b.disabled = false;
  } }, cls === "main" ? "Dummy buy" : "Buy");
  return b;
};

const money = v => v == null ? "–" : (v < 0 ? "−" : v > 0 ? "+" : "") + (isCoin() ? "$" + (Math.abs(v) >= 1000 ? dollars : cents).format(Math.abs(v)) : "₹" + inr.format(Math.abs(v)));
const tone = v => v == null || Math.abs(v) < .005 ? "soft" : v > 0 ? "up" : "down";
const KINDS = [["all", "All"], ["live", "Live"], ["past", "Past dates"]];
let tradeKind = "all", tradesRefresh = () => {};

// Trades are dated in India time everywhere, as the prices are.
const marketDay = () => new Date(Date.now() + 5.5 * 36e5).toISOString().slice(0, 10);
// Asks for a date, price and number of shares. Used to add, change and sell.
function tradeForm({ symbol, name, sell, trade, done, cancel }) {
  const day = h("input", { type: "date", id: "t-date", max: marketDay(), min: sell ? trade.buy_date : null, value: trade && !sell ? trade.buy_date : marketDay() });
  const cost = h("input", { type: "number", id: "t-price", min: 0, step: "any", inputmode: "decimal", value: trade && !sell ? plain(trade.buy_price) : null });
  const count = h("input", { type: "number", id: "t-shares", min: isCoin() ? 0 : 1, max: sell ? trade.shares : null, step: "any", inputmode: isCoin() ? "decimal" : "numeric", value: trade ? trade.shares : null });
  const note = sell ? null : h("input", { type: "text", id: "t-note", maxlength: 500, value: trade?.note, placeholder: "Such as: weekly RSI at its lowest ever" });
  const hint = h("p", { class: "soft small", role: "status" }), msg = h("p", { class: "error", role: "alert" }), go = h("button", { class: "main", type: "submit" }, sell ? "Record sale" : trade ? "Save changes" : "Add dummy buy");
  let found = null, mine = 0, typed = Boolean(trade && !sell), counted = Boolean(trade);  // what the person typed is kept when the date changes
  function total() {
    const p = +cost.value, n = +count.value;
    hint.textContent = [found && (found.day === day.value ? `Closing price on ${date(found.day)}: ${price(found.price)}.` : `Last closing price by then, on ${date(found.day)}: ${price(found.price)}.`),
      p && n ? sell ? `Profit or loss: ${money((p - trade.buy_price) * n)}.` : `Total: ${price(p * n)}.` : ""].filter(Boolean).join(" ");
  }
  async function look() {
    const ask = ++mine;
    if (!day.value) return;
    msg.textContent = "";
    try {
      const f = await tradeWork("price", { symbol, date: day.value });
      if (ask !== mine) return;
      found = f;
      if (!typed) cost.value = f.price;
      if (!counted) { const n = amountFor(market) / f.price; count.value = isCoin() ? +n.toPrecision(6) : Math.max(1, Math.floor(n)); }
    } catch (e) { if (ask !== mine) return; found = null; if (!typed) cost.value = ""; msg.textContent = e.message; }
    total();
  }
  day.addEventListener("change", look);
  cost.addEventListener("input", () => { typed = cost.value !== ""; total(); });
  count.addEventListener("input", () => { counted = count.value !== ""; total(); });
  look();
  const field = (label, input) => h("div", { class: "field" }, h("label", { for: input.id }, label), input);
  return h("form", { class: "tradeform", onsubmit: async e => {
    e.preventDefault();
    go.disabled = true; msg.textContent = "";
    // The close is sent as no price, so that nothing is lost to rounding.
    const body = { date: day.value, shares: count.value, price: typed ? cost.value : null };
    if (note) body.note = note.value;
    try { await (trade ? change(trade, sell ? "sell" : "edit", body) : tradeWork("buy", { ...body, symbol })); done(); }
    catch (x) { msg.textContent = x.message; go.disabled = false; }
  } }, h("h3", {}, name), h("div", { class: "row" }, field(sell ? "Sold on" : "Bought on", day), field(`Price per ${M.unit} (${M.sign})`, cost), field(isCoin() ? "Number of coins" : "Shares", count)),
    note ? field("Why you bought it (optional)", note) : null, hint, msg, h("div", { class: "acts" }, go, h("button", { type: "button", onclick: cancel }, "Cancel")));
}
function openDialog(title, options) {
  const box = h("dialog", { "aria-label": title, onclose: () => box.remove() });
  box.append(h("h2", {}, title), tradeForm({ ...options, cancel: () => box.close(), done: () => { box.close(); tradesRefresh(); } }));
  document.body.append(box);
  box.showModal();
}

function trackRecord(d) {
  const t = d.totals, tile = (label, value, cls, sub) => h("div", {}, h("dt", {}, label), h("dd", { class: cls }, value), sub ? h("span", { class: "soft small" }, sub) : null);
  return h("dl", { class: "tiles" },
    tile("Total profit or loss", money(t.profit), tone(t.profit), t.profit_pct == null ? "" : `${pct(t.profit_pct)} on the money used`),
    tile("Still holding", money(t.open_profit), tone(t.open_profit), t.open ? `${price(t.invested)} is now worth ${price(t.worth)}` : "Nothing held"),
    tile("Booked from sales", money(t.booked), tone(t.booked), t.sold ? `${t.sold} sold, held ${Math.round(t.average_held)} days on average` : "Nothing sold yet"),
    tile("Winning sales", t.win_rate == null ? "–" : pct(t.win_rate, false), "", t.sold ? `${t.won} of ${t.sold}. ${[t.average_win != null && `Average win ${pct(t.average_win)}.`, t.average_loss != null && `Average loss ${pct(t.average_loss)}.`].filter(Boolean).join(" ")}` : "Shows after your first sale"),
    tile(isCoin() ? "Against Bitcoin" : "Against the Nifty 500", money(t.ahead), tone(t.ahead), t.ahead == null ? `${M.index} prices not read yet` : `The same money in ${isCoin() ? "Bitcoin" : "the index"}: ${money(t.index_profit)}`));
}
// Which conditions at the time of buying led to profits.
const RSI_BANDS = [["Below 30", 0, 30], ["30 to 40", 30, 40], ["40 to 60", 40, 60], ["Above 60", 60, 101]];
const SCORE_BANDS = [["Below 45", 0, 45], ["45 to 59", 45, 60], ["60 to 74", 60, 75], ["75 and above", 75, 101]];
function whatWorked(rows) {
  const box = h("div", {});
  const table = (title, bandsOf, key) => {
    const groups = bandsOf.map(([label, from, to]) => [label, rows.filter(r => r[key] != null && r[key] >= from && r[key] < to)]).filter(g => g[1].length);
    return groups.length ? h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, [title, "Trades", "In profit", "Average result"].map((x, i) => h("th", { scope: "col", class: i ? "r" : null }, x)))),
      h("tbody", {}, groups.map(([label, g]) => { const avg = g.reduce((a, r) => a + r.profit_pct, 0) / g.length;
        return h("tr", {}, h("td", {}, label), h("td", { class: "r" }, g.length), h("td", { class: "r" }, `${g.filter(r => r.profit > 0).length} of ${g.length}`), h("td", { class: "r " + tone(avg) }, pct(avg))); })))) : null;
  };
  const draw = () => box.replaceChildren(h("div", { class: "two tight" }, [table(`${FRAMES[frame].name} RSI when bought`, RSI_BANDS, "rsi_" + frame[0]), table("Score when bought", SCORE_BANDS, "score")].filter(Boolean)));
  draw();
  return h("section", { class: "panel" }, h("div", { class: "read partline" }, h("div", {}, h("h2", {}, "What worked"), h("p", { class: "soft small" }, "Sold and held trades together. A handful of trades can be luck. The score is known only for buys made on the day.")), frameButtons(draw)), box);
}
function profitChart(d) {
  const t = d.timeline;
  if (!t || t.days.length < 2) return null;
  const rupees = v => isCoin() ? (v < 0 ? "−" : "") + axis(Math.abs(v)) : (v < 0 ? "−" : "") + "₹" + (Math.abs(v) >= 1e5 ? (Math.abs(v) / 1e5).toFixed(1) + "L" : inr.format(Math.abs(v)));
  const chart = lineChart({ days: t.days, values: t.mine, second: t.index, height: 240, format: rupees, label: "Total profit or loss over time", onHover: (i, e) => {
    chart.point(i);
    if (i == null) return hideTip();
    showTip(e.clientX, e.clientY, h("div", { class: "soft" }, date(isoDay(t.days[i]))), h("div", {}, h("b", {}, money(t.mine[i])), " your trades"), h("div", {}, h("b", {}, money(t.index[i])), " " + M.index));
  } });
  return h("section", { class: "panel pad" }, h("div", { class: "partline" }, h("h2", {}, "Profit or loss over time"), h("div", {}, h("span", { class: "key" }, h("i"), "Your trades"), h("span", { class: "key" }, h("i", { class: "secondkey" }), `Same money in ${isCoin() ? "Bitcoin" : "the Nifty 500"}`))), chart);
}
function tradeTables(d) {
  const held = d.rows.filter(r => !r.sell_date), sold = d.rows.filter(r => r.sell_date).sort((a, b) => b.sell_date.localeCompare(a.sell_date) || b.id - a.id);
  const result = r => h("td", { class: "r" }, h("strong", { class: tone(r.profit) }, money(r.profit)), h("span", { class: "under " + tone(r.profit) }, pct(r.profit_pct)));
  const versus = r => h("td", { class: "r opt" }, r.index_pct == null ? "–" : h("span", { class: tone(r.profit_pct - r.index_pct), title: `${M.index}: ${pct(r.index_pct)}` }, pct(r.profit_pct - r.index_pct)));
  const act = (label, fn, r) => h("button", { class: "small-button", "aria-label": `${label} ${r.name}`, onclick: async () => { try { await fn(); } catch (e) { toast(e.message); } } }, label);
  const removeIt = r => act("Remove", async () => { await change(r, "remove"); await tradesRefresh(); toast(`Removed ${r.name}.`, ["Undo", async () => { await change(r, "restore"); await tradesRefresh(); }]); }, r);
  const stockCell = r => { const td = who(r); td.append(...[r.past ? h("span", {}, "Past dates") : null, r.note ? h("span", { class: "why" }, r.note) : null, r.fall ? h("span", { class: "why" }, `Fell over 25% in one day, on ${date(r.fall)}. That can be a split-off the free prices missed.`) : null].filter(Boolean)); return td; };
  const table = (title, heads, rows, empty) => h("section", { class: "panel" }, h("div", { class: "read" }, h("h2", {}, title)), rows.length ? h("div", { class: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, heads.map(([x, c]) => h("th", { scope: "col", class: c }, x)))), h("tbody", {}, rows))) : h("p", { class: "pad soft" }, empty));
  return [
    table("Holding now", [[M.One], ["Bought on"], [M.units[0].toUpperCase() + M.units.slice(1), "r"], ["Buying price", "r"], ["Price now", "r"], ["Profit or loss", "r"], ["Against " + M.index, "r opt"], ["Days held", "r opt"], ["Actions", "r"]],
      held.map(r => h("tr", {}, stockCell(r), h("td", { class: "num nowrap" }, date(r.buy_date)), h("td", { class: "r" }, amountOf(r.shares)), h("td", { class: "r" }, price(r.buy_price)), h("td", { class: "r" }, price(r.price)), result(r), versus(r), h("td", { class: "r opt" }, r.held),
        h("td", {}, h("div", { class: "acts end" }, act("Sell", () => openDialog("Record a dummy sale", { symbol: r.symbol, name: r.name, trade: r, sell: true }), r), act("Edit", () => openDialog("Change this trade", { symbol: r.symbol, name: r.name, trade: r }), r), removeIt(r))))),
      `Nothing here yet. Press Buy beside any ${M.one}, or add one above.`),
    sold.length ? table("Sold", [[M.One], ["Bought on"], ["Sold on"], [M.units[0].toUpperCase() + M.units.slice(1), "r"], ["Buying price", "r"], ["Selling price", "r"], ["Profit or loss", "r"], ["Against " + M.index, "r opt"], ["Days held", "r opt"], ["Actions", "r"]],
      sold.map(r => h("tr", {}, stockCell(r), h("td", { class: "num nowrap" }, date(r.buy_date)), h("td", { class: "num nowrap" }, date(r.sell_date)), h("td", { class: "r" }, amountOf(r.shares)), h("td", { class: "r" }, price(r.buy_price)), h("td", { class: "r" }, price(r.sell_price)), result(r), versus(r), h("td", { class: "r opt" }, r.held),
        h("td", {}, h("div", { class: "acts end" }, act("Undo sale", async () => { await change(r, "reopen"); await tradesRefresh(); }, r), removeIt(r)))))) : null];
}
const tradesCsv = rows => saveCsv(`${today()}-${M.file}trades`, [[M.One, "Code", "Status", "Bought on", "Buying price", isCoin() ? "Coins" : "Shares", "Sold on", "Price now or sold at", "Profit or loss", "Profit or loss %", M.index + " %", "Days held", "Daily RSI when bought", "Weekly RSI when bought", "Monthly RSI when bought", "Score when bought", "Past dates", "Note"],
  ...rows.map(r => [r.name, r.code, r.sell_date ? "Sold" : "Holding", r.buy_date, plain(r.buy_price), r.shares, r.sell_date, plain(r.price), r.profit.toFixed(2), r.profit_pct.toFixed(2), r.index_pct?.toFixed(2), r.held, r.rsi_d?.toFixed(1), r.rsi_w?.toFixed(1), r.rsi_m?.toFixed(1), r.score, r.past ? "Yes" : "No", r.note])]);

async function tradesPage() {
  const box = h("div", { class: "stack" }), stamp = h("p", { class: "soft small", role: "status" });
  let data = null, asked = 0;
  const csv = h("button", { onclick: () => tradesCsv(data.rows) }, "Download CSV");
  function draw(d) {
    data = d;
    csv.disabled = !d.rows.length;
    stamp.textContent = d.problem || (d.as_of ? `Closing prices from ${date(d.as_of)}. Profit and loss change once a day, when the dashboard updates.` : "");
    box.replaceChildren(...[d.count ? trackRecord(d) : null, d.rows.length ? profitChart(d) : null, tradeTables(d), d.rows.length > 2 ? whatWorked(d.rows) : null].flat().filter(Boolean));
  }
  tradesRefresh = async () => {
    const mine = ++asked, d = await tradeWork("view", { kind: tradeKind }).catch(e => { stamp.textContent = e.message; });
    if (d && mine === asked) draw(d);
  };
  const pickKind = h("div", { class: "ranges", role: "group", "aria-label": "Which trades to show" }, KINDS.map(([key, label]) => h("button", { type: "button", "aria-pressed": String(key === tradeKind), onclick: async e => {
    tradeKind = key;
    for (const b of e.target.parentNode.children) b.setAttribute("aria-pressed", String(b === e.target));
    const mine = ++asked, d = await tradeWork("view", { kind: key }).catch(x => { stamp.textContent = x.message; });
    if (d && mine === asked) draw(d);
  } }, label)));
  const adding = h("div", {});
  const search = () => adding.replaceChildren(finder(r => {
    adding.replaceChildren(tradeForm({ symbol: r.symbol, name: r.name, cancel: search, done: () => { search(); toast(`Added ${r.name}.`); tradesRefresh(); } }));
    $("#t-date").focus();
  }));
  search();
  const amount = h("input", { type: "number", id: "t-amount", min: isCoin() ? 1 : 100, step: isCoin() ? 10 : 100, value: amountFor(market), style: "width:130px", onchange: () => {
    const least = isCoin() ? 1 : 100, n = Math.min(1e9, Math.max(least, Math.floor(+amount.value) || least));
    amount.value = n;
    try { localStorage.setItem("amount-" + market, n); toast(`Each Buy click now uses about ${price(n)}.`); } catch { toast(NO_ROOM); }
  } });
  box.append(h("p", { class: "soft" }, worker ? "Reading your trades…" : "Getting ready. This takes a few seconds the first time…"));
  csv.disabled = true;
  tradesRefresh().then(() => { if (!data) box.replaceChildren(); });
  return h("div", { class: "stack" },
    h("div", { class: "head" }, h("div", {}, h("h1", {}, "My trades"), h("p", {}, "Practise with dummy trades and see if you would have made money. No real money is used and no order is placed. Your trades are saved only in this browser, so nobody else can see them.")), h("div", { class: "acts" }, pickKind, csv)),
    h("section", { class: "panel pad" }, h("h2", {}, `Add a ${M.one}`), h("p", { class: "soft small", style: "margin:4px 0 14px" }, "Use today's date, or a past one to backtest: record the buy, then sell it on a later date. A Buy click uses the last closing price. To use the price you see right now, add the trade here and type it in."), adding,
      h("div", { class: "framepick", style: "margin-top:16px" }, h("label", { for: "t-amount" }, `Each Buy click uses about ${M.sign}`), amount)),
    stamp, box, h("p", { class: "soft small" }, (isCoin() ? "Exchange fees and taxes" : "Brokerage, taxes and dividends") + " are not counted. “Live” trades were recorded on the day. “Past dates” were picked with hindsight, so they say less about skill. Clearing this browser's data erases your trades, and Safari can erase them if you stay away for a week, so download the CSV now and then."));
}

// --- shell -----------------------------------------------------------------

let ticket = 0;
function pickMarket(key) {
  market = key; M = MARKETS[key]; keep("market", key);
  Object.assign(lowsView, { text: "", sector: "", only: "all", show: 50 });
  document.querySelectorAll("[data-market]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.market === key)));
  $("nav [data-page=ask]").textContent = `Find ${M.many}`;
  $("nav [data-page=stock]").textContent = `${M.One} analysis`;
  $("#toast").hidden = true;
}
document.querySelectorAll("[data-market]").forEach(b => b.addEventListener("click", () => {
  if (b.dataset.market === market) return;
  pickMarket(b.dataset.market);
  // One stock's page has no twin on the other side, so go to the list it came from.
  if (location.hash.split("/")[2]) location.hash = "#/" + page; else route();
}));
async function route(stay) {
  hideTip();
  const [, name = "lows", raw] = location.hash.split("/"), mine = ++ticket;
  let arg = raw;
  try { arg = raw && decodeURIComponent(raw); } catch { /* a broken link, shown as not found */ }
  const side = arg && (arg.endsWith("-USD") ? "crypto" : "stocks");
  if (side && side !== market) pickMarket(side);
  page = ["lows", "ask", "stock", "trades"].includes(name) ? name : "lows";
  document.querySelectorAll("nav a").forEach(a => a.dataset.page === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  let view;
  try { view = await (page === "ask" ? askPage() : page === "stock" ? stockPage(arg) : page === "trades" ? tradesPage() : arg ? lowsDetail(arg) : lowsPage()); }
  catch (e) { view = failed(e); }
  if (mine !== ticket) return;
  main.replaceChildren(...[view].flat());
  const title = $("h1", main);
  document.title = (title ? title.textContent + " | " : "") + "Stock Radar";
  if (stay !== true) scrollTo(0, 0);
}
async function start() {
  try {
    meta = await load("meta.json");
    growwPages = await load("groww.json").catch(() => ({}));
  } catch (e) { return main.replaceChildren(failed(e)); }
  const old = Date.now() / 1000 - meta.updated > 3 * 86400;
  $("#status").textContent = `${old ? "Not updated since" : "Updated"} ${clock(meta.updated)}`;
  $("#status").classList.toggle("error", old);
  addEventListener("hashchange", route);
  route();
}
pickMarket(market);
start();
