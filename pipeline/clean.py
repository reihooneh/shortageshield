"""Step 1: parse the two TGA Medicine Shortage Reports Database exports into one tidy events table.

Each row of the exports is one product (ARTG entry) with one shortage or discontinuation episode.
Output: data/events.parquet with one row per episode.
"""
import csv, io, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EXPORT_DATE = pd.Timestamp("2026-10-15")  # both exports were generated on this date


def read_export(path):
    text = path.read_text(encoding="utf-8-sig")
    text = text[text.index('"ARTG ID"'):]
    rows = list(csv.reader(io.StringIO(text)))
    header, body = rows[0], rows[1:]
    body = [r[: len(header)] for r in body if len(r) >= len(header) - 1 and r[0].strip()]
    return pd.DataFrame(body, columns=header)


def norm_ingredient(s):
    """Normalise the active ingredient string to a molecule key.

    'atorvastatin calcium trihydrate' and 'atorvastatin calcium' -> 'atorvastatin'.
    Combination products keep every component, sorted, joined by ' + '.
    """
    salts = r"\b(hydrochloride|hydrobromide|dihydrochloride|sodium|potassium|calcium|magnesium|besilate|besylate|maleate|mesilate|mesylate|fumarate|hemifumarate|tartrate|succinate|citrate|acetate|sulfate|sulphate|phosphate|dihydrate|monohydrate|trihydrate|sesquihydrate|hemihydrate|hydrate|anhydrous|bromide|chloride|nitrate|lactate|gluconate|stearate|propionate|dipropionate|valerate|furoate|xinafoate|hyclate|disodium|dipotassium|trometamol|tromethamine|meglumine|arginine|lysine|erbumine|tosilate|tosylate|napsilate|pamoate|embonate|decanoate|enanthate|palmitate|benzoate|salicylate|oxalate|malate|bitartrate|hydrogen|axetil|cilexetil|medoxomil|ethyl|methyl|as|and)\b"
    parts = []
    for p in str(s).split("~"):
        p = p.lower().strip()
        p = re.sub(r"\bacid tartrate\b|\bpentahydrate\b|\bdimesilate\b|\bhemiheptahydrate\b|\bheptahydrate\b|\bdecahydrate\b|\btetrahydrate\b", " ", p)
        p = re.sub(r"\(.*?\)", " ", p)
        p = re.sub(salts, " ", p)
        p = re.sub(r"[^a-z0-9\- ]", " ", p)
        p = re.sub(r"\s+", " ", p).strip()
        p = {"lignocaine": "lidocaine", "frusemide": "furosemide", "paracetamol ": "paracetamol"}.get(p, p)
        if p:
            parts.append(p)
    parts = sorted(set(parts))
    return " + ".join(parts) if parts else str(s).lower().strip()


def form_group(f):
    f = str(f).lower()
    if "inject" in f or "infusion" in f: return "Injection"
    if "tablet" in f: return "Tablet"
    if "capsule" in f: return "Capsule"
    if any(k in f for k in ["oral liquid", "solution", "suspension", "syrup", "elixir", "mixture"]) and "eye" not in f: return "Liquid"
    if any(k in f for k in ["eye", "ear"]): return "Eye/ear"
    if any(k in f for k in ["inhal", "aerosol", "spray", "powder for inhalation"]): return "Inhaled/spray"
    if any(k in f for k in ["cream", "ointment", "gel", "lotion", "patch", "transdermal", "paste"]): return "Topical/patch"
    return "Other"


def parse_date(s):
    s = str(s).strip()
    return pd.to_datetime(s, format="%d/%m/%Y", errors="coerce") if s else pd.NaT


def build():
    arch = read_export(DATA / "tga_archived_shortages_2026-10-15.csv")
    act = read_export(DATA / "tga_active_shortages_2026-10-15.csv")
    arch["source"] = "archive"
    act["source"] = "active"
    arch["Shortage status"] = arch.apply(
        lambda r: "Discontinued" if r["Deletion from market"].strip() else "Resolved", axis=1)
    cols = ["ARTG ID", "ARTG name", "Active ingredients", "Dosage form", "Sponsor",
            "Shortage status", "Supply impact start date", "Supply impact end date",
            "Deletion from market", "Shortage impact rating", "Reason", "source"]
    ev = pd.concat([arch.reindex(columns=cols), act.reindex(columns=cols + ["Availability", "Management action"])],
                   ignore_index=True)
    ev = ev.rename(columns={
        "ARTG ID": "artg", "ARTG name": "name", "Active ingredients": "ingredients_raw",
        "Dosage form": "form_raw", "Sponsor": "sponsor", "Shortage status": "status",
        "Supply impact start date": "start", "Supply impact end date": "end",
        "Deletion from market": "deletion", "Shortage impact rating": "impact",
        "Reason": "reason", "Availability": "availability", "Management action": "action"})
    for c in ["start", "end", "deletion"]:
        ev[c] = ev[c].map(parse_date)
    ev["molecule"] = ev["ingredients_raw"].map(norm_ingredient)
    ev["form"] = ev["form_raw"].map(form_group)
    ev["sponsor"] = ev["sponsor"].str.strip()
    ev["reason"] = ev["reason"].fillna("").str.strip().replace("", "Not stated")
    ev["impact"] = ev["impact"].fillna("").str.strip()
    ev["is_shortage"] = ev["status"].isin(["Current", "Resolved", "Anticipated"])
    # A shortage episode needs a start date; discontinuations are kept but flagged.
    ev = ev.drop_duplicates(subset=["artg", "start", "end", "deletion", "status"])
    ev.to_pickle(DATA / "events.pkl")
    return ev


if __name__ == "__main__":
    ev = build()
    sh = ev[ev.is_shortage & ev.start.notna()]
    print("episodes total", len(ev), "| shortage episodes with start", len(sh),
          "| discontinuations", (ev.status == "Discontinued").sum())
    print("molecules", ev.molecule.nunique(), "| sponsors", ev.sponsor.nunique())
    print("start range", sh.start.min().date(), "->", sh.start.max().date())
    print(sh.groupby(sh.start.dt.year).size().to_dict())
    print(ev.status.value_counts().to_dict())
    print(ev.molecule.value_counts().head(15).to_dict())
