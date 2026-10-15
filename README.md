# ShortageShield

Predicting Australian medicine shortages, and the ones they cause, before they reach the shelf.

**Reihaneh Rahmati** · Bachelor of Computer Science, Western Sydney University · Optimise 26 (Innovation Project)

- **Live site:** https://reihooneh.github.io/shortageshield/
- **Code:** https://github.com/reihooneh/shortageshield

## The problem
Medicine shortages are now a constant part of Australian healthcare. In January 2025 the Royal Australasian College of Physicians reported more than 400 medicines in shortage and noted that Australia imports about 90% of its medicines. Since mandatory reporting began in 2019, suppliers have reported **7,512** shortages affecting **863** different medicines to the Therapeutic Goods Administration (TGA). On 15 October 2026, **434** products were short, 43 of them rated critical.

## What it does
| Page | What it answers |
|---|---|
| Risk Radar | Which medicines are likely to start a new shortage in the next 6 months, with a range and the reasons (SHAP) |
| Domino Lab | If one brand runs out, how likely are the other brands of the same medicine to follow (3D, Monte Carlo) |
| Response Planner | Where spare stock should go between Western Sydney pharmacies (minimum-cost flow optimiser) |
| Evidence | How the model performed on 2024–2026 shortages it had never seen |
| Method | Data, models, assumptions and limits |

## Results
- **Backtest:** trained on reports up to 2023, tested every quarter from Jan 2024 to Apr 2026 on 866 medicines. Ranking score (AUC) **0.784** against **0.762** for the rule of thumb "short in the last year". The model ranked better in **10 of 10** quarters.
- **Domino effect:** after one brand of a medicine starts a shortage, another brand of the same medicine starts one within 90 days **39.4%** of the time, against **24.9%** for a random 90-day window: **1.59×** (90% bootstrap interval 1.48–1.69). Between different medicines in the same group the lift was only 1.07×.
- **Supplier-reported knock-ons:** 261 reports give the reason "unexpected increase in demand due to other sponsors unable to supply".
- **Duration:** median shortage length 57 days (Kaplan–Meier, counting shortages still running).

## Reproduce every number
```
pip install -r requirements.txt
python pipeline/clean.py      # merge the two TGA exports
python pipeline/model.py      # risk model, backtest, SHAP, bootstrap ranges (about 3 minutes)
python pipeline/domino.py     # domino lift, survival curves, substitute network
python pipeline/site_data.py  # package JSON for the website
python build.py               # build the pages into docs/
```
The website is the `docs/` folder (plain HTML, no build tools needed to view it). To preview locally: `cd docs && python -m http.server`, then open http://localhost:8000.

## Data
- TGA Medicine Shortage Reports Database, active and archived exports generated 15 October 2026 (`data/`).
- ABS Census 2021 adult population and SEIFA 2021 IRSD for 13 Western Sydney councils (`data/western_sydney_councils.json`), used only by the Response Planner.

## Limits
Public records show shortages, not stock levels, so the Response Planner uses clearly labelled **simulated** stock at real town-centre locations. The model predicts recurrence for medicines that have been short before. The domino lift shows that shortages cluster; part of it may be shared causes such as one ingredient supplier. Substitute groups follow standard pharmacological classes; only a prescriber or pharmacist can decide a switch. Not medical advice.

## Licence
MIT, see `LICENSE`.
