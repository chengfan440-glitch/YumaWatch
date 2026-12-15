# YumaWatch — architecture

Real-time, multi-signal anomaly detection for Bittensor subnets.
Track 2 (Developer Tools & Infrastructure), 2026 Bittensor Global Hackathon.

## What it is

An open-source, free tool for subnet operators and stakers. It reads public
metagraph state once per subnet tempo, runs six rule-based detector classes
over the series, and publishes explainable alerts on a static site: what
deviated, by how much, why it matters, and the detector's observed alert rate.
No TAO, no wallet, no chain writes, no ML — pure rules over public data.

## Components

```
sampler (Phase 1, ../sampler/)      YumaWatch (Phase 2, this repo)
  sampler.py daemon                  detectors/
    - probe every 10 min               engine.py     CLI: read DB -> incidents.json + seed/
    - full snapshot on tempo flip      features.py   per-(subnet, tempo) feature extraction
    - Top 20 subnets by emission       detectors.py  D1-D6, pure functions
    - SQLite: snapshots.sqlite3        baselines.py  rolling median/MAD/robust z/EMA
                                       backtest.py   case registry + FP table (scaffold)
  data/snapshots.sqlite3 (read-only)
                                     frontend/       static site (GitHub Pages)
                                       index.html    overview
                                       incidents.html incidents + D4 watchlist
                                       subnet.html   per-subnet charts + weight heatmap
                                       backtest.html case registry + FP table
                                       data/         incidents.json, backtest.json, seed/
```

## Data flow

1. **Sample.** The Phase 1 daemon samples the Top 20 subnets by per-block
   emission, storing a full metagraph snapshot per subnet per tempo
   (`tempo_index = block // tempo`). Neurons, sparse weights, bonds, and
   40 hyperparameters per snapshot. ~125 KB/snapshot, ~45 MB/day.
2. **Feature extraction** (`features.py`). One feature row per
   (subnet, tempo): per-block emission, miner/owner/burn shares, mean
   consensus, stale-validator count, price proxy (aggregate tao/alpha
   stake ratio), min_burn, immunity remaining, rich weight vectors
   (>=10 nonzero edges), per-coldkey total stake.
3. **Detection** (`detectors.py`). Six pure-function detector classes over
   the feature series; baselines need >=10 tempo points (MIN_POINTS).
   Subnets below that are "warming up" and produce no alerts.
4. **Episode dedup + rates** (`engine.py`). Level-based signals are merged
   into one incident per maximal run of consecutive tempos. Each incident
   gets the detector's observed alert rate per subnet-week on the window
   (an honest observed rate — NOT a calibrated false-positive probability;
   calibration vs labeled cases is Phase 3).
5. **Publish.** `incidents.json` + per-subnet seed aggregates
   (`seed/<netuid>.json`, tempos + latest weights clipped to top-20 x
   top-20) feed the static frontend. The ~90 MB SQLite DB is never
   committed; only the small seed JSON is.

## Key measured facts (2026-12-09, 674 snapshots / 36 subnets)

- `trust` and `rank` are 0.0 for **all** neurons in the SDK 11.x fetch
  view, so D3 uses `consensus`, `incentive`, `dividends`, `last_update`.
- Subnet-total per-block emission is perfectly flat tempo-to-tempo, so D1
  tracks per-neuron emission moves and owner share, not the subnet total.
- Weights are sparse: a subnet can have 256 validators with bonds but
  only ~10 with nonzero weight edges. Detectors never assume a dense matrix.
- Cosine similarity on weight vectors is ~1.0 for most rich pairs, so D4
  uses exact duplicates + a mutual-bond gate (see DETECTORS.md).
- Coldkey stake deltas are extremely volatile; D6 needs materiality floors
  (|rel| > 25% AND |delta| > 100 TAO) on top of the z-score.
- Sampling rhythm is once per tempo (~72 min for tempo 360), not per block.

## Determinism and reproducibility

`engine.py` is deterministic for a fixed DB: re-running on the same
snapshots reproduces identical incidents, watchlist, rates, and seed
data (only `generated_at` changes). No network access, no randomness,
no wall-clock dependence in the detectors (the DB's `sampled_at` is
the only time input). To reproduce a published run, keep the DB file;
the repo ships only the seed aggregates.

## What is NOT built here (Phase 3, Dec 25–Jan 2)

- Backtest detection/lead-time scoring against the five real cases
  (needs archive data for the case windows — all five predate sampling).
- Pitch deck / GTM summary and the demo video.
- The GitHub repo itself and GitHub Pages enablement (parent room, browser).
