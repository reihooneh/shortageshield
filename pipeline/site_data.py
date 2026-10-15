"""Step 4: package everything the website needs into small JSON files (site/data/)."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from classes import MOLECULE_CLASS

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"; OUT = ROOT / "docs" / "data"
NOW = pd.Timestamp("2026-10-15")

ev = pd.read_pickle(DATA / "events.pkl")
sh = ev[ev.is_shortage & ev.start.notna()]
risk = json.load(open(OUT / "risk.json"))
dom = json.load(open(OUT / "domino.json"))
surv = json.load(open(OUT / "survival.json"))

# ---- headline numbers (all computed, never typed)
s19 = sh[(sh.start >= "2019-01-01") & (sh.start <= NOW)]
stats = {
    "export_date": "15 October 2026",
    "reports_since_2019": int(len(s19)),
    "medicines_affected_since_2019": int(s19.molecule.nunique()),
    "current": int((ev.status == "Current").sum()),
    "anticipated": int((ev.status == "Anticipated").sum()),
    "current_critical": int(((ev.status == "Current") & (ev.impact == "Critical")).sum()),
    "current_unavailable": int(((ev.status == "Current") & (ev.availability == "Unavailable")).sum()),
    "discontinued_records": int((ev.status == "Discontinued").sum()),
    "suppliers": int(ev.sponsor.nunique()),
    "per_year": {str(y): int(n) for y, n in s19.groupby(s19.start.dt.year).size().items() if y <= 2025},
    "reasons_since_2019": {k: int(v) for k, v in s19.reason.value_counts().items()},
    "manufacturing_share": float((s19.reason == "Manufacturing").mean()),
    "median_days": surv["overall"]["median"],
}
json.dump(stats, open(OUT / "stats.json", "w"), indent=1)

# ---- per-medicine detail: history, brands, current shortages
qs = pd.period_range("2019Q1", "2026Q3", freq="Q")
cur_by_mol = {}
for c in surv["current"]:
    cur_by_mol.setdefault(c["molecule"], []).append(c)
# supplier track record: shortage reports per product over the last 2 years
prods = ev.groupby("sponsor").artg.nunique()
eps2y = sh[sh.start >= NOW - pd.Timedelta(days=730)].groupby("sponsor").size()
track = (eps2y.reindex(prods.index).fillna(0) / prods)

mol = {}
scored = {d["molecule"] for d in risk["items"]}
for m, g in ev[ev.molecule.isin(scored)].groupby("molecule"):
    gs = g[g.is_shortage & g.start.notna()]
    hist = gs.start.dt.to_period("Q").value_counts().reindex(qs, fill_value=0).astype(int).tolist()
    brands = []
    for sp, gb in g.groupby("sponsor"):
        short_now = bool(((gb.status == "Current")).any())
        disc = bool((gb.status == "Discontinued").any() and not (gb.status.isin(["Current", "Anticipated"])).any()
                    and gb[gb.status == "Discontinued"].deletion.fillna(gb.start).max() < NOW)
        brands.append({"sponsor": sp, "products": int(gb.artg.nunique()),
                       "name": gb.sort_values("start").name.iloc[-1].split(" ")[0].title(),
                       "short_now": short_now, "anticipated": bool((gb.status == "Anticipated").any()), "gone": disc,
                       "episodes": int(len(gb[gb.is_shortage])), "track": round(float(track.get(sp, 0)), 3)})
    brands.sort(key=lambda b: (b["gone"], -b["products"]))
    mol[m] = {"hist": hist, "brands": brands, "current": cur_by_mol.get(m, [])[:12],
              "reasons": {k: int(v) for k, v in gs.reason.value_counts().items()}}
json.dump({"quarters": [str(q) for q in qs], "m": mol}, open(OUT / "molecules.json", "w"), separators=(",", ":"))

# ---- simulated pharmacy network for the Response Planner (locations: real Western Sydney town centres)
hp = json.load(open(DATA / "western_sydney_councils.json"))
irsd = {a["name"]: a["irsd"] for a in hp["areas"]}
ph = [{"name": s["name"], "lga": s["lga"], "lat": s["lat"], "lon": s["lon"], "irsd": irsd[s["lga"]], "type": s["type"]}
      for s in hp["sites"] if s["type"] in ("shopping", "station")]
json.dump({"note": "Pharmacy stock and demand are SIMULATED. Locations are real Western Sydney town centres.",
           "councils": [{"name": a["name"], "lat": a["lat"], "lon": a["lon"], "irsd": a["irsd"], "adults": a["adults"]} for a in hp["areas"]],
           "pharmacies": ph}, open(OUT / "pharmacies.json", "w"), indent=1)
print(json.dumps({k: v for k, v in stats.items() if k not in ("reasons_since_2019",)}, indent=1))
print("molecules.json", round((OUT / "molecules.json").stat().st_size / 1e3), "KB; pharmacies", len(ph))
for f in OUT.glob("*.json"): print(f.name, round(f.stat().st_size / 1e3), "KB")
