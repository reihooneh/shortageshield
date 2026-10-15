"""Step 2: risk model.

Question: for a medicine (molecule) that has had a shortage reported before, will a NEW shortage
of it start in the next 6 months?

* Unit: molecule x cutoff date (quarterly cutoffs).
* Features use only reports whose supply impact started before the cutoff (no peeking ahead).
* Honest test: train on cutoffs up to 1 Jul 2023 (targets end by 31 Dec 2023),
  test on cutoffs 1 Jan 2024 .. 1 Apr 2026 (shortages that started 2024-2026).
* Compared with the simple rule a pharmacist might use: 'had a shortage in the last 12 months'.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

sys.path.insert(0, str(Path(__file__).parent))
from classes import MOLECULE_CLASS

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "docs" / "data"
OUT.mkdir(parents=True, exist_ok=True)
NOW = pd.Timestamp("2026-10-15")
H = pd.Timedelta(days=182)

ev = pd.read_pickle(DATA / "events.pkl")
sh = ev[ev.is_shortage & ev.start.notna()].copy()
sh = sh[sh.start >= "2017-01-01"]
disc = ev[ev.status == "Discontinued"].copy()
disc["gone"] = disc["deletion"].fillna(disc["start"])

FORMS = ["Injection", "Tablet", "Capsule", "Liquid", "Topical/patch", "Eye/ear", "Inhaled/spray", "Other"]
REASONS = {"Manufacturing": "r_manuf", "Commercial Changes / Commercial viability": "r_comm",
           "Unexpected increase in consumer demand": "r_demand",
           "Unexpected increase in demand due to other sponsors unable to supply": "r_cascade",
           "Transport / Logistic issues / Storage capacity issues": "r_transport"}

mol_form = ev.groupby("molecule")["form"].agg(lambda s: s.value_counts().index[0])
mol_class = {m: MOLECULE_CLASS.get(m) for m in ev.molecule.unique()}

sh_by_mol = {m: g.sort_values("start") for m, g in sh.groupby("molecule")}
disc_by_mol = {m: g for m, g in disc.groupby("molecule")}
all_by_mol = {m: g for m, g in ev.groupby("molecule")}


_ctx = {}
def context(t):
    """Market-wide signals at cutoff t: overall shortage activity and each supplier's track record."""
    if t in _ctx: return _ctx[t]
    past = sh[sh.start < t]
    allp = ev[(ev.start < t) | (ev.deletion < t)]
    prods = allp.groupby("sponsor").artg.nunique()
    eps = past[past.start >= t - pd.Timedelta(days=730)].groupby("sponsor").size()
    rate = (eps.reindex(prods.index).fillna(0) / prods).to_dict()
    c = {"g90": int((past.start >= t - pd.Timedelta(days=90)).sum()),
         "g365": int((past.start >= t - pd.Timedelta(days=365)).sum()), "rate": rate}
    _ctx[t] = c
    return c


def features(m, t):
    g = sh_by_mol.get(m)
    past = g[g.start < t] if g is not None else sh.iloc[:0]
    n_all = len(past)
    f = {}
    f["n_past"] = n_all
    f["n_12m"] = int((past.start >= t - pd.Timedelta(days=365)).sum())
    f["n_6m"] = int((past.start >= t - pd.Timedelta(days=182)).sum())
    f["n_24m"] = int((past.start >= t - pd.Timedelta(days=730)).sum())
    f["quarters_short_2y"] = int(past[past.start >= t - pd.Timedelta(days=730)].start.dt.to_period("Q").nunique())
    f["days_since_last"] = float((t - past.start.max()).days) if n_all else 3650.0
    active = past[(past.end.isna()) | (past.end > t)]
    f["active_products_now"] = len(active)
    f["active_critical_now"] = int((active.impact == "Critical").sum())
    a = all_by_mol[m]
    a = a[(a.start < t) | (a.deletion < t)]
    sponsors = set(a.sponsor)
    d = disc_by_mol.get(m)
    gone = set(d[d.gone < t].sponsor) if d is not None else set()
    f["sponsors_seen"] = len(sponsors)
    f["sponsors_discontinued"] = len(gone & sponsors)
    f["sponsors_remaining"] = max(len(sponsors - gone), 0)
    f["products_seen"] = a.artg.nunique()
    cx = context(t)
    f["market_starts_90d"] = cx["g90"]; f["market_starts_365d"] = cx["g365"]
    live = list(sponsors - gone) or list(sponsors)
    rates = [cx["rate"].get(s, 0.0) for s in live]
    f["supplier_track_record"] = float(np.mean(rates)) if rates else 0.0
    f["worst_supplier_record"] = float(np.max(rates)) if rates else 0.0
    f["recency_weighted"] = float(np.exp(-(t - past.start).dt.days / 180.0).sum()) if n_all else 0.0
    for r, k in REASONS.items():
        f[k] = float((past.reason == r).mean()) if n_all else 0.0
    f["share_critical"] = float((past.impact == "Critical").mean()) if n_all else 0.0
    done = past[past.end.notna() & (past.end <= t)]
    f["median_past_duration"] = float((done.end - done.start).dt.days.clip(lower=0).median()) if len(done) else -1.0
    f["combination"] = int(" + " in m)
    fm = mol_form.get(m, "Other")
    for x in FORMS:
        f["form_" + x] = int(fm == x)
    # Domino signals: other medicines in the same substitute group currently short / recently started
    c = mol_class.get(m)
    if c:
        sib = [s for s, cc in mol_class.items() if cc == c and s != m]
        sp = sh[sh.molecule.isin(sib) & (sh.start < t)]
        f["class_active_now"] = int(((sp.end.isna()) | (sp.end > t)).sum())
        f["class_started_90d"] = int((sp.start >= t - pd.Timedelta(days=90)).sum())
        f["in_class"] = 1
    else:
        f["class_active_now"] = 0; f["class_started_90d"] = 0; f["in_class"] = 0
    return f


def target(m, t):
    g = sh_by_mol.get(m)
    if g is None: return 0
    return int(((g.start >= t) & (g.start < t + H)).any())


def panel(cutoffs, with_target=True):
    rows = []
    for t in cutoffs:
        known = sh[sh.start < t].molecule.unique()
        for m in known:
            f = features(m, t); f["molecule"] = m; f["t"] = t
            if with_target: f["y"] = target(m, t)
            rows.append(f)
    return pd.DataFrame(rows)


train_cut = pd.date_range("2019-07-01", "2023-07-01", freq="QS")
test_cut = pd.date_range("2024-01-01", "2026-04-01", freq="QS")
print("building panels...", flush=True)
tr = panel(train_cut); te = panel(test_cut)
FEATS = [c for c in tr.columns if c not in ("molecule", "t", "y")]
print("train rows", len(tr), "pos rate", tr.y.mean().round(3), "| test rows", len(te), "pos rate", te.y.mean().round(3))

clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                     min_samples_leaf=40, l2_regularization=1.0, random_state=26)
clf.fit(tr[FEATS], tr.y)
p = clf.predict_proba(te[FEATS])[:, 1]
base = (te.n_12m > 0).astype(float)  # 'short in last 12 months, will be short again'
base_score = te.n_12m + te.n_24m / 10  # the same rule, as a ranking (more recent shortages first)


def topk_stats(score, y, k_frac=0.2):
    out = []
    for t, g in te.assign(s=score, y=y).groupby("t"):
        k = max(1, int(len(g) * k_frac))
        top = g.nlargest(k, "s")
        out.append((top.y.sum(), g.y.sum(), k))
    caught = sum(a for a, b, k in out); total = sum(b for a, b, k in out); flagged = sum(k for a, b, k in out)
    return caught / total, caught / flagged


auc_m = roc_auc_score(te.y, p); ap_m = average_precision_score(te.y, p)
auc_b = roc_auc_score(te.y, base_score); ap_b = average_precision_score(te.y, base_score)
rec_m, prec_m = topk_stats(p, te.y); rec_b, prec_b = topk_stats(base_score, te.y)
# Rule as a yes/no flag
flag = base.astype(bool)
rule_recall = te.y[flag].sum() / te.y.sum(); rule_prec = te.y[flag].mean(); rule_flag_share = flag.mean()
# Model flagging the same number of molecules as the rule, per cutoff
def match_rule(score):
    caught = 0; tot = te.y.sum(); fl = 0
    for t, g in te.assign(s=score).groupby("t"):
        k = int((g.n_12m > 0).sum()); top = g.nlargest(k, "s"); caught += top.y.sum(); fl += k
    return caught / tot, caught / fl
mr_rec, mr_prec = match_rule(p)

# Calibration by decile
cal = te.assign(p=p).assign(bin=lambda d: pd.qcut(d.p, 10, labels=False, duplicates="drop")).groupby("bin").agg(pred=("p", "mean"), obs=("y", "mean"), n=("y", "size"))

metrics = {
    "train_cutoffs": [str(train_cut[0].date()), str(train_cut[-1].date())],
    "test_cutoffs": [str(test_cut[0].date()), str(test_cut[-1].date())],
    "train_rows": int(len(tr)), "test_rows": int(len(te)),
    "test_molecules": int(te.molecule.nunique()), "test_positive_rate": float(te.y.mean()),
    "auc_model": float(auc_m), "auc_rule": float(auc_b), "ap_model": float(ap_m), "ap_rule": float(ap_b),
    "top20_recall_model": float(rec_m), "top20_recall_rule": float(rec_b),
    "top20_precision_model": float(prec_m), "top20_precision_rule": float(prec_b),
    "rule_recall": float(rule_recall), "rule_precision": float(rule_prec), "rule_flag_share": float(rule_flag_share),
    "matched_recall_model": float(mr_rec), "matched_precision_model": float(mr_prec),
    "brier_model": float(brier_score_loss(te.y, p)),
    "calibration": [{"pred": float(r.pred), "obs": float(r.obs), "n": int(r.n)} for r in cal.itertuples()],
}
print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in metrics.items() if k != "calibration"}, indent=1))

# Per-quarter comparison for the Evidence page
perq = []
for t, g in te.assign(p=p).groupby("t"):
    perq.append({"t": str(t.date()), "auc_model": float(roc_auc_score(g.y, g.p)) if g.y.nunique() > 1 else None,
                 "auc_rule": float(roc_auc_score(g.y, g.n_12m + g.n_24m / 10)) if g.y.nunique() > 1 else None,
                 "positives": int(g.y.sum()), "n": int(len(g))})
metrics["per_quarter"] = perq

# ---- Final model on all labelled cutoffs, then score NOW
all_cut = pd.date_range("2019-07-01", "2026-04-01", freq="QS")
full = pd.concat([tr, te[te.t.isin(all_cut)], panel([c for c in all_cut if c not in set(train_cut) | set(test_cut)])], ignore_index=True)
final = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                       min_samples_leaf=40, l2_regularization=1.0, random_state=26).fit(full[FEATS], full.y)
now = panel([NOW], with_target=False)
now["risk"] = final.predict_proba(now[FEATS])[:, 1]

# Uncertainty: bootstrap the training data 30 times, report the 10th-90th percentile risk
rng = np.random.default_rng(26)
boot = []
for b in range(30):
    idx = rng.integers(0, len(full), len(full))
    mb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40,
                                        l2_regularization=1.0, random_state=b).fit(full.iloc[idx][FEATS], full.iloc[idx].y)
    boot.append(mb.predict_proba(now[FEATS])[:, 1])
boot = np.array(boot)
now["risk_lo"] = np.percentile(boot, 10, axis=0); now["risk_hi"] = np.percentile(boot, 90, axis=0)
now["risk"] = np.median(np.vstack([boot, now["risk"].values[None, :]]), axis=0)

# Recalibration: shortages became less frequent after 2023, so raw scores run high.
# Map scores to the 2024-26 reality with a one-variable logistic fit (Platt scaling) on the test period.
from sklearn.linear_model import LogisticRegression
lg = lambda q: np.log(np.clip(q, 1e-4, 1 - 1e-4) / (1 - np.clip(q, 1e-4, 1 - 1e-4)))
platt = LogisticRegression(C=1e6).fit(lg(p).reshape(-1, 1), te.y)
cal_ = lambda q: platt.predict_proba(lg(np.asarray(q)).reshape(-1, 1))[:, 1]
metrics["platt"] = [float(platt.coef_[0][0]), float(platt.intercept_[0])]
for c in ["risk", "risk_lo", "risk_hi"]:
    now[c] = cal_(now[c].values)

# Explanations: SHAP values (each feature's push up or down on this medicine's risk, in log-odds)
import shap
expl = shap.TreeExplainer(final)
sv = expl.shap_values(now[FEATS])
base_val = float(np.atleast_1d(expl.expected_value)[0])

LABEL = {
    "n_past": "shortages reported since 2017", "n_12m": "shortages in the last 12 months", "n_6m": "shortages in the last 6 months",
    "n_24m": "shortages in the last 2 years", "quarters_short_2y": "quarters with a shortage (last 2 years)",
    "days_since_last": "time since the last shortage", "active_products_now": "brands short right now",
    "active_critical_now": "critical shortages right now", "sponsors_seen": "suppliers on record",
    "sponsors_discontinued": "suppliers that have left the market", "sponsors_remaining": "suppliers still on record",
    "products_seen": "products on record", "market_starts_90d": "shortages across all medicines (last 90 days)",
    "market_starts_365d": "shortages across all medicines (last year)", "supplier_track_record": "suppliers' recent shortage record",
    "worst_supplier_record": "least reliable supplier's record", "recency_weighted": "how recent its shortages were", "r_manuf": "past shortages caused by manufacturing",
    "r_comm": "past shortages for commercial reasons", "r_demand": "past demand spikes",
    "r_cascade": "past knock-on shortages from other suppliers", "r_transport": "past transport problems",
    "share_critical": "share of past shortages rated critical", "median_past_duration": "how long past shortages lasted",
    "combination": "combination product", "class_active_now": "substitutes short right now",
    "class_started_90d": "substitutes that ran short in the last 90 days", "in_class": "has common substitutes",
}
for x in FORMS: LABEL["form_" + x] = f"form: {x.lower()}"

ev_named = ev.assign(n=ev["name"].str.split().str[0])
pretty = {}
for m, g in ev.groupby("molecule"):
    pretty[m] = m
risk_list = []
for i, r in now.reset_index(drop=True).iterrows():
    contrib = sorted(zip(FEATS, sv[i]), key=lambda z: -abs(z[1]))[:4]
    m = r.molecule
    risk_list.append({
        "molecule": m, "class": mol_class.get(m), "form": mol_form.get(m),
        "risk": round(float(r.risk), 4), "lo": round(float(r.risk_lo), 4), "hi": round(float(r.risk_hi), 4),
        "active": int(r.active_products_now), "critical": int(r.active_critical_now),
        "n12": int(r.n_12m), "npast": int(r.n_past), "suppliers": int(r.sponsors_remaining),
        "why": [{"f": LABEL.get(f, f), "v": round(float(v), 3), "x": (round(float(r[f]), 2) if isinstance(r[f], (float, np.floating)) else int(r[f]))} for f, v in contrib],
    })
risk_list.sort(key=lambda d: -d["risk"])
json.dump({"generated": str(NOW.date()), "horizon_days": 182, "base_logodds": base_val, "items": risk_list},
          open(OUT / "risk.json", "w"), separators=(",", ":"))

# Global importance (mean |SHAP|)
imp = pd.Series(np.abs(sv).mean(0), index=FEATS).sort_values(ascending=False)
metrics["importance"] = [{"f": LABEL.get(k, k), "v": float(v)} for k, v in imp.head(10).items()]
json.dump(metrics, open(OUT / "metrics.json", "w"), indent=1)
print("now scored", len(now), "top 10:")
print(pd.DataFrame(risk_list)[["molecule", "risk", "lo", "hi", "active", "n12"]].head(10))
