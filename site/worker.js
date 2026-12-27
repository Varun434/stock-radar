// Runs the question reader in the browser with Pyodide, away from the page so that nothing freezes.
import { loadPyodide } from "./pyodide/pyodide.mjs";

const SETUP = `
import gzip, json, sys, types
from array import array
sys.path.insert(0, "/app")
import radar
for missing in ("db", "yahoo"):  # the file and network parts, which are not needed here
    module = types.ModuleType("radar." + missing)
    sys.modules["radar." + missing] = module
    setattr(radar, missing, module)
from radar import config, screener

stocks = {}

def running(steps):
    out, at = array("i"), 0
    for n in steps:
        at += n
        out.append(at)
    return out

def add(market, packed):
    rows = json.loads(gzip.decompress(packed.to_py()))
    for x in rows:
        for f in x["frames"].values():
            f["tail"] = array("d", (v / 100 for v in f["tail"]))
            f["days"] = running(f["days"])
    stocks[market] = rows

def answer(q, frame, market, nifty):
    coin = market == "crypto"
    spec = screener.parse(q[:500], frame, market)
    rows = [x for x in stocks[market] if x["nifty"]] if nifty else stocks[market]
    note = None
    for g in spec["groups"]:
        for f in g:
            if f["f"] == "rsi_kept" and all(len(x["frames"][f["frame"]]["tail"]) < f["bars"] for x in rows):
                note = "This shared version keeps about 2 years of daily and 5 years of weekly RSI for questions, so it cannot check a period that long. Try monthly RSI."
    return json.dumps({"question": q, "frame": frame, "uses_frame": spec.get("uses_frame", False), "too_long": note, **screener.run(spec, rows, coin)})
`;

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
  py.runPython(SETUP);
  return py;
}

onmessage = async ({ data: { id, q, frame, market, nifty, version } }) => {
  try {
    ready ??= start(version).catch(e => { ready = null; throw e; });
    const py = await ready;
    if (!loaded.has(market)) {
      loaded.set(market, get(`${market}/screen.gz`, version).then(r => r.arrayBuffer()).then(b => py.globals.get("add")(market, new Uint8Array(b)))
        .catch(e => { loaded.delete(market); throw e; }));
    }
    await loaded.get(market);
    postMessage({ id, result: JSON.parse(py.globals.get("answer")(q, frame, market, nifty)) });
  } catch (e) {
    console.error(e);
    postMessage({ id, error: e.name === "PythonError" ? "That question could not be checked. Try wording it another way." : e.message || "Something went wrong. Try again." });
  }
};
