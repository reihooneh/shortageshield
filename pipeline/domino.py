"""Step 3: how long shortages last (survival analysis) and whether they spread (the domino effect).

Outputs site/data/domino.json, survival.json and network.json.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from classes import MOLECULE_CLASS, CLASSES

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"; OUT = ROOT / "docs" / "data"
NOW = pd.Timestamp("2026-10-15")
rng = np.random.default_rng(26)

ev = pd.read_pickle(DATA / "events.pkl")
sh = ev[ev.is_shortage & ev.start.notna() & (ev.start >= "2019-01-01")].copy()
CASCADE = "Unexpected increase in demand due to other sponsors unable to supply"

# ---------------------------------------------------------------- 1. Brand-to-brand dominoes
D = lambda x: x.values.astype("datetime64[D]").astype(np.int64)  # dates as day numbers
starts = sh[["molecule", "sponsor", "start", "reason"]].copy()
starts["d"] = D(starts.start)
by_mol = {m: (g.d.values, g.sponsor.values) for m, g in starts.sort_values("d").groupby("molecule")}


def prior_other(m, sp, d, days=180):
    dd, ss = by_mol[m]
    msk = (ss != sp) & (dd < d) & (dd >= d - days)
    return msk.any()

cas = starts[starts.reason == CASCADE]
cas_hit = np.mean([prior_other(r.molecule, r.sponsor, r.d) for r in cas.itertuples()])
oth = starts[starts.reason != CASCADE]
oth_hit = np.mean([prior_other(r.molecule, r.sponsor, r.d) for r in oth.itertuples()])

# ---------------------------------------------------------------- 2. Does a shortage raise the chance of the next one?
# For molecules with 2+ suppliers: after one supplier's shortage starts, does ANOTHER supplier's product
# start a shortage within 90 days? Compared with the chance of any shortage start in a random 90-day window.
month_d = D(pd.Series(pd.date_range("2019-07-01", "2026-06-01", freq="MS")))
LAST = D(pd.Series([pd.Timestamp("2026-07-01")]))[0]
multi = ev.groupby("molecule").sponsor.nunique()
multi = sorted(m for m in multi[multi >= 2].index if m in by_mol)


def mol_counts(m, step=1):
    dd, ss = by_mol[m]
    ch = cn = 0
    for d, sp in zip(dd, ss):
        if d > LAST: continue
        cn += 1; ch += ((ss != sp) & (dd > d) & (dd <= d + 90)).any()
    bh = sum(((dd > t) & (dd <= t + 90)).any() for t in month_d[::step]); bn = len(month_d[::step])
    return ch, cn, bh, bn


cnt = {m: mol_counts(m) for m in multi}
tot = np.array(list(cnt.values())).sum(0)
same_cond, same_base, same_n = tot[0] / tot[1], tot[2] / tot[3], int(tot[1])
boots = []
for _ in range(300):
    smp = rng.choice(len(multi), len(multi), replace=True)
    t2 = np.array([cnt[multi[i]] for i in smp]).sum(0)
    boots.append((t2[0] / t2[1]) / (t2[2] / t2[3]))
lift_lo, lift_hi = np.percentile(boots, [5, 95])

# Same substitute group: after medicine A in a group starts a shortage, does a DIFFERENT medicine in the
# group start one within 90 days? Baseline: from a random month, does a different group member start one?
grp = {}
for c, ms in CLASSES.items():
    ms = [m for m in ms if m in by_mol]
    if len(ms) < 2: continue
    gg = starts[starts.molecule.isin(ms)]
    trig = gg.assign(mon=gg.start.dt.to_period("M")).drop_duplicates(["molecule", "mon"])
    gd, gm = gg.d.values, gg.molecule.values
    ch = cn = bh = bn = 0
    for r in trig.itertuples():
        if r.d > LAST: continue
        cn += 1; ch += ((gm != r.molecule) & (gd > r.d) & (gd <= r.d + 90)).any()
    for m in ms:
        for t in month_d:
            bn += 1; bh += ((gm != m) & (gd > t) & (gd <= t + 90)).any()
    grp[c] = (ch, cn, bh, bn)
per_class = {c: {"cond": v[0] / v[1] if v[1] else None, "base": v[2] / v[3], "triggers": int(v[1])} for c, v in grp.items()}
tg = np.array(list(grp.values())).sum(0)
cls_cond, cls_base, cls_n = tg[0] / tg[1], tg[2] / tg[3], int(tg[1])

domino = {
    "cascade_reason_records": int(len(cas)),
    "cascade_reason_share_with_prior_other_supplier": float(cas_hit),
    "other_reason_share_with_prior_other_supplier": float(oth_hit),
    "same_molecule": {"after_shortage": float(same_cond), "any_month": float(same_base), "lift": float(same_cond / same_base),
                      "lift_90ci": [float(lift_lo), float(lift_hi)], "triggers": int(same_n)},
    "same_group": {"after_shortage": float(cls_cond), "any_month": float(cls_base), "lift": float(cls_cond / cls_base), "triggers": int(cls_n)},
    "per_class": per_class,
}
print(json.dumps({k: v for k, v in domino.items() if k != "per_class"}, indent=1))

# ---------------------------------------------------------------- 3. Survival: how long do shortages last?
dur = sh[sh.status.isin(["Resolved", "Current"])].copy()
dur["event"] = (dur.status == "Resolved").astype(int)
dur["days"] = np.where(dur.event == 1, (dur.end - dur.start).dt.days, (NOW - dur.start).dt.days)
dur = dur[(dur.days >= 0) & (dur.start <= NOW)]


def km(days, event, grid=None):
    d = pd.DataFrame({"t": days, "e": event}).sort_values("t")
    times = np.sort(d.t[d.e == 1].unique())
    s, out = 1.0, [(0, 1.0)]
    n_at = len(d)
    ts = d.t.values; es = d.e.values
    for t in times:
        at_risk = (ts >= t).sum(); deaths = ((ts == t) & (es == 1)).sum()
        s *= 1 - deaths / at_risk
        out.append((int(t), s))
    curve = pd.DataFrame(out, columns=["t", "s"])
    med = curve[curve.s <= 0.5].t.min()
    def at(x): return float(curve[curve.t <= x].s.iloc[-1])
    return curve, (int(med) if pd.notna(med) else None), at


def downsample(curve, upto=730):
    pts = []
    for x in list(range(0, 61, 3)) + list(range(63, upto + 1, 14)):
        pts.append([x, round(float(curve[curve.t <= x].s.iloc[-1]), 4)])
    return pts


surv = {"n": int(len(dur)), "censored": int((dur.event == 0).sum())}
c, med, at = km(dur.days, dur.event)
surv["overall"] = {"median": med, "p_over_90": at(90), "p_over_180": at(180), "p_over_365": at(365), "curve": downsample(c)}
groups = {}
for name, g in dur.groupby("reason"):
    if len(g) < 60: continue
    c, med, at = km(g.days, g.event)
    groups[name] = {"n": int(len(g)), "median": med, "p_over_180": at(180), "curve": downsample(c)}
surv["by_reason"] = groups
imp = {}
for name, g in dur.groupby("impact"):
    if len(g) < 60: continue
    c, med, at = km(g.days, g.event)
    imp[name] = {"n": int(len(g)), "median": med, "p_over_180": at(180), "curve": downsample(c)}
surv["by_impact"] = imp
forms = {}
for name, g in dur.groupby("form"):
    if len(g) < 80: continue
    c, med, at = km(g.days, g.event)
    forms[name] = {"n": int(len(g)), "median": med, "p_over_180": at(180)}
surv["by_form"] = forms

# Remaining-time estimate for each CURRENT shortage: conditional on how long it has already lasted,
# using the curve for its reason: median of S(t)/S(elapsed).
curves = {}
for name, g in dur.groupby("reason"):
    curves[name] = km(g.days, g.event)[0] if len(g) >= 60 else None
overall_curve = km(dur.days, dur.event)[0]
cur = ev[(ev.status == "Current") & ev.start.notna()].copy()
cur_items = []
for r in cur.itertuples():
    cv = curves.get(r.reason)
    if cv is None: cv = overall_curve
    el = max(0, (NOW - r.start).days)
    s_el = float(cv[cv.t <= el].s.iloc[-1])
    cond = cv[cv.t > el].assign(c=lambda d: d.s / s_el) if s_el > 0 else cv.iloc[:0]
    hit = cond[cond.c <= 0.5]
    rem = int(hit.t.min() - el) if len(hit) else None
    cur_items.append({"molecule": r.molecule, "name": r.name, "sponsor": r.sponsor, "impact": r.impact,
                      "availability": r.availability, "reason": r.reason, "start": str(r.start.date()),
                      "sponsor_end": str(r.end.date()) if pd.notna(r.end) else None, "elapsed": el,
                      "model_remaining_median": rem, "action": r.action if isinstance(r.action, str) else None})
surv["current"] = cur_items
print("survival median overall", surv["overall"]["median"], {k: v["median"] for k, v in groups.items()})

# ---------------------------------------------------------------- 4. Substitute network for the Domino Lab
risk = {d["molecule"]: d for d in json.load(open(OUT / "risk.json"))["items"]}
nodes, links = [], []
cls_prob = {c: (v["cond"] if v["cond"] is not None and v["triggers"] >= 15 else cls_cond) for c, v in per_class.items()}
for c, ms in CLASSES.items():
    ms = [m for m in ms if m in risk]
    for m in ms:
        r = risk[m]
        nodes.append({"id": m, "class": c, "risk": r["risk"], "active": r["active"], "critical": r["critical"],
                      "suppliers": r["suppliers"], "n12": r["n12"]})
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            links.append({"s": ms[i], "t": ms[j]})
network = {"nodes": nodes, "links": links, "class_spread": cls_prob, "classes": list(CLASSES.keys())}
print("network nodes", len(nodes), "links", len(links))

json.dump(domino, open(OUT / "domino.json", "w"), indent=1)
json.dump(surv, open(OUT / "survival.json", "w"), separators=(",", ":"))
json.dump(network, open(OUT / "network.json", "w"), separators=(",", ":"))
