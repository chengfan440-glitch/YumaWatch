# YumaWatch — architecture

Real-time, multi-signal anomaly detection for Bittensor subnets.
Track 2 (Developer Tools & Infrastructure), 2026 Bittensor Global Hackathon.

## What it is

An open-source, free tool for subnet operators and stakers. It reads public
metagraph state once per subnet tempo, runs six rule-based detector classes
over the series (five alerting; D4 weight-copying is a watchlist only,
since Phase 3 — no threshold survives calibration), and publishes
explainable alerts on a static site: what deviated, by how much, why it
matters, and the detector's observed alert rate. No TAO, no wallet, no
chain writes, no ML — pure rules over public data.

## Components

```
sampler (Phase 1, ../sampler/)      YumaWatch (Phase 2, this repo)
  sampler.py daemon                  detectors/
    - probe every 10 min               engine.py     CLI: read DB -> incidents.json + seed/
    - full snapshot on tempo flip      features.py   per-(subnet, tempo) feature extraction
    - Top 20 subnets by emission       detectors.py  D1-D6, pure functions
    - SQLite: snapshots.sqlite3        baselines.py  rolling median/MAD/robust z/EMA
                                       backtest.py   case registry + FP table (scored, Phase 3)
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
   40 hyperparameters per snapshot. Phase 4 adds the D1 mechanism fields
   per snapshot: `emission_enabled` (the subnet emission on/off flag) and
   `emission_weights` (owner/validator/miner split shares), both read at
   the snapshot's block; the archive fetcher captures the same two fields
   for backtest reads. ~125 KB/snapshot, ~45 MB/day.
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
  uses exact duplicates (Phase 3: watchlist-only — the mutual-bond gate
  was removed, see DETECTORS.md).
- Coldkey stake deltas are extremely volatile; D6 needs materiality floors
  (|rel| > 25% AND |delta| > 100 TAO) on top of the z-score.
- Sampling rhythm is once per tempo (~72 min for tempo 360), not per block.

## Backtest (Phase 3, 2026-12-25 — scored, not a scaffold)

The five ground-truth cases predate sampling (started 2026-12-07), so
scoring them needs archive chain reads. Method, all free and read-only:

- **Tool:** bittensor SDK 11.3.17 in a local venv
  (`scripts/` in the project root — `archive_backtest.py`,
  `archive_b.py`); `Client.subnets.metagraph(netuid, block=...)` plus
  single storage reads (`SubtensorModule.MinBurn`,
  `subnet_emission_weights`). No API key, no login, no wallet.
- **Endpoints:** `wss://archive.chain.opentensor.ai:443` first, then
  `wss://bittensor-finney.api.onfinality.io/public-ws` when the archive
  node's historical-work budget exhausted
  (`RpcPolicyError: budget_exhausted`); a third pool exists
  (`wss://archive.sub.latent.to:443`, unused). Single metagraph reads
  take ~2–6 s; batched `subnets.all()` at old blocks fails twice over
  (OnFinality 429 on the query-map burst; `DissolveCleanupQueue` storage
  missing from the June 2026 runtime) — case B was scored with targeted
  per-subnet reads instead (SN95/SN118, the named halted subnets).
- **Block → time:** 12 s/block, anchored at block 9637382 =
  2026-12-02T23:04:00Z (TAO Observer pin) and verified against the live
  tip: implied 12.002 s/block anchor→tip. Case windows are 3–8 sampled
  blocks each (sparse by necessity — archive budget); baseline-gated
  rules (≥10 points) cannot fire on such short series, which the scoring
  notes where it matters.
- **Scoring:** the saved reads are adapted to the same feature dicts the
  engine uses and run through the real `detectors.py` (no separate
  backtest logic). Verdicts, lead times (vs public discovery) and FP
  counts are in `frontend/data/backtest.json`; raw reads in
  `backtest-archive/raw/*.json` (reproducible without re-hitting the
  archive). Result (Phase 4 re-validation, 2026-12-25): detection 75%
  primary / 100% suite-level; tuning set B/C/E 3/3 detected-or-partial,
  holdout A/D 1/1 tested (A untested — the 2024 runtime has no metagraph
  runtime API for SDK 11.3.17; D detected — lead >=4,788 min, lower
  bound). B detected with no positive lead claimed (the flag flip and
  the public announcement coincide).
  Taostats was not used: its metagraph-history endpoint needs an API key
  (registration).
- **What the backtest changed:** D4 downgraded to watchlist-only
  (calibration in `docs/DETECTORS.md`); the two D1 gap fixes were
  implemented and re-validated in Phase 4 (2026-12-25, 12/12 checks,
  `scripts/d1_revalidate.py`) — the thresholds were the specified values,
  not fitted to the holdout case.

## Determinism and reproducibility

`engine.py` is deterministic for a fixed DB: re-running on the same
snapshots reproduces identical incidents, watchlist, rates, and seed
data (only `generated_at` changes). No network access, no randomness,
no wall-clock dependence in the detectors (the DB's `sampled_at` is
the only time input). To reproduce a published run, keep the DB file;
the repo ships only the seed aggregates.

## What is NOT built here (Phase 4, Jan 3–8 freeze; Phase 5, Jan 9–11 submit)

- The demo video.
- The GitHub repo itself and GitHub Pages enablement (parent room, browser).

(Done 2026-12-25, ahead of the freeze: the two D1 sub-signals the backtest
specified — `emission_disabled`, `emission_split_change` — implemented +
re-validated on the holdout, then re-scored; see docs/DETECTORS.md §D1.)
