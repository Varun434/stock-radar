// Runs the question reader and the dummy trades in the browser with Pyodide, away from the page so that nothing freezes.
import { loadPyodide } from "./pyodide/pyodide.mjs";

let ready = null;
const loaded = new Map();

async function get(path, version) {
  const r = await fetch(`data/${path}?v=${version}`);
  if (!r.ok) throw new Error("The data could not be read. Check your internet connection and try again.");
  return r;
}
async function start(version) {
  const [py, code] = await Promise.all([loadPyodide(), get("code.json", version).then(r => r.json())]);
  py.FS.mkdirTree("/app/radar");
  for (const [name, text] of Object.entries(code)) py.FS.writeFile(`/app/radar/${name}.py`, text);
  py.runPython("import sys; sys.path.insert(0, '/app'); from radar import browser");
  return py;
}

const inside = (py, name, ...args) => py.globals.get("browser")[name](...args);
const prices = new Map();  // symbols whose prices Python already holds

async function loadPrices(py, symbol, version) {
  const index = symbol.startsWith("^");
  const path = index ? "index.json" : `rsi/daily/${encodeURIComponent(symbol.replaceAll("&", "_"))}.json`;
  const r = await fetch(`data/${path}?v=${version}`);
  if (r.status === 404) return;  // no longer listed, so its trades keep their last known figures
  if (!r.ok) throw new Error("The prices could not be read. Check your internet connection and try again.");
  inside(py, "add_prices", symbol, await r.text());
}
async function answer(py, { q, frame, market, nifty, version }) {
  if (!loaded.has(market)) {
    loaded.set(market, get(`${market}/screen.gz`, version).then(r => r.arrayBuffer()).then(b => inside(py, "add_stocks", market, new Uint8Array(b)))
      .catch(e => { loaded.delete(market); throw e; }));
  }
  await loaded.get(market);
  return inside(py, "answer", q, frame, market, nifty);
}
async function trade(py, { action, body, trades, amount, market, version }) {
  const wanted = new Set([market === "crypto" ? "BTC-USD" : "^CRSLDX", ...trades.filter(t => !t.removed && t.symbol.endsWith("-USD") === (market === "crypto")).map(t => t.symbol)]);
  if (body.symbol) wanted.add(body.symbol);
  await Promise.all([...wanted].map(s => {
    if (!prices.has(s)) prices.set(s, loadPrices(py, s, version).catch(e => { prices.delete(s); throw e; }));
    return prices.get(s);
  }));
  let stock = null;
  if (action === "buy") stock = await get(`stock/${encodeURIComponent(body.symbol.replaceAll("&", "_"))}.json`, version).then(r => r.text());
  return inside(py, "trade", action, JSON.stringify(body), JSON.stringify(trades), amount, market, stock);
}

onmessage = async ({ data }) => {
  const { id, kind, version } = data;
  try {
    ready ??= start(version).catch(e => { ready = null; throw e; });
    const result = JSON.parse(await (kind === "trade" ? trade : answer)(await ready, data));
    postMessage(result.problem_with_input ? { id, error: result.problem_with_input } : { id, result });
  } catch (e) {
    console.error(e);
    postMessage({ id, error: e.name !== "PythonError" ? e.message || "Something went wrong. Try again."
      : kind === "trade" ? "That did not work. Reload the page and try again." : "That question could not be checked. Try wording it another way." });
  }
};
