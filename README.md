# YumaWatch

Real-time, multi-signal anomaly detection for Bittensor subnets.
Track 2 (Developer Tools & Infrastructure), 2026 Bittensor Global Hackathon.
Target: 1st / 2nd place.

Open-source, free, no TAO, no wallet, no chain writes. It reads public
metagraph state once per subnet tempo, runs six rule-based detector classes,
and publishes explainable alerts on a static site.

## Quick start

```bash
# 1. Run the engine (reads the Phase 1 sampler DB read-only)
cd yuma-watch
python3 detectors/engine.py
# -> frontend/data/incidents.json + frontend/data/seed/*.json

# 2. Serve the frontend
cd frontend && python3 -m http.server 8000
# -> http://localhost:8000/ (index, incidents, subnet, backtest pages)
```

No dependencies beyond Python 3.8+ stdlib. The engine needs the sampler DB
at `../data/snapshots.sqlite3` (relative to `yuma-watch/`); use `--db` /
`--out` to override. `--no-seed` skips the per-subnet seed export.

## Layout

```
detectors/
  engine.py      CLI: read DB -> incidents.json + seed aggregates
  features.py    per-(subnet, tempo) feature extraction (read-only DB)
  detectors.py   D1-D6, pure functions over feature series
  baselines.py   rolling median/MAD/robust z/EMA, MIN_POINTS=10
  backtest.py    case registry + FP table scaffold (detection scoring: Phase 3)
frontend/
  index.html     overview (counts, rates, latest incidents, subnets)
  incidents.html full incidents table + D4 suspected-copying watchlist
  subnet.html    per-subnet metric charts + validator->miner weight heatmap
  backtest.html  5 real ground-truth cases + FP table (scaffold status)
  style.css      shared styles (no external libs)
  data/          generated: incidents.json, backtest.json, seed/*.json
docs/
  ARCHITECTURE.md  components, data flow, determinism
  DETECTORS.md     per-detector specs, triggers, measured calibration
run-log.md       build log (shell-append only)
```

## Detectors (see docs/DETECTORS.md for the full spec)

| ID | Watches | Incidents on sampled data |
|----|---------|---------------------------|
| D1 | Emission jumps (halts, owner-share jumps, miner moves) | 190 |
| D2 | Miner burn (burn jumps, share collapse, persistent high burn) | 82 |
| D3 | Consensus / trust (mean-consensus drops, stale validators) | 87 |
| D4 | Suspected weight-copying (exact duplicates + mutual-bond gate) | 76 (+513 watchlist) |
| D5 | Deregistration risk (price-proxy EMA rank + immunity) | 4 (first alerts — price-proxy falls) |
| D6 | Large flows (material coldkey stake moves) | 185 |

Sampled data at last run (2026-12-15 refresh on the frozen full window): 3,065 snapshots, 40 subnets
(35 with baseline >= 10 tempos, 5 warming up), 1.00 weeks. 624 incidents total.
6 of 6 detectors produce alerts; D5 fired its first 4 incidents (all `price_ema_fall` warnings:
SN57 Roa -46.7%, SN26 Pocket -24.3%, SN16 bitads -27.4%, SN47 Optia -20.2% vs the early window).
Previous run (2026-12-09, 674 snapshots, 0.22 weeks): 118 incidents (D1 42 / D2 22 / D3 15 /
D4 20 / D5 0 / D6 19, 167 watchlist).

## Key measured facts (not assumptions)

- `trust` and `rank` are 0.0 for all neurons in the SDK 11.x fetch view —
  D3 uses `consensus`, `incentive`, `last_update` instead.
- Cosine similarity on weight vectors is ~1.0 for most rich pairs, so D4
  uses exact duplicates + a mutual-bond gate; exact duplicates alone go
  on the watchlist (23.0% base rate on the full window — 7,582 of 32,975
  rich-validator pairs per snapshot, up from 16% on the 2026-12-09 2-day
  window — disclosed on each entry).
- D6 needs materiality floors (|rel| > 25% AND |delta| > 100 TAO) on the
  z-rule, else it fires 681 times in 2 days on flat coldkey histories.
- Level-based signals are merged into one incident per episode.
- `fp_rate` on every incident is the **observed** alert rate per
  subnet-week on the sampled window — NOT a calibrated false-positive
  probability. Calibration vs the five labeled backtest cases
  (2024-07-02 $8M theft; 2026-06-22 57-subnet halt; 2026-12-02 Roa
  100% burn; 2026-12-02 Axonry owner cap; 2026-11-30 multi-subnet
  burn jumps) is Phase 3 (Dec 25–Jan 2) and needs archive data, since
  all five cases predate sampling (started 2026-12-07).

## Status

- Phase 1 (sampler): done — stopped gracefully 2026-12-14 23:29, DB frozen
  (3,065 snapshots / 982 probes, integrity ok). Watchdog hook disabled; do not restart.
- Phase 2 (this build): detectors + frontend done, verified (see run-log);
  refreshed 2026-12-15 on the frozen full window (624 incidents, 6 of 6 detectors firing).
- Phase 3: backtest scoring + docs + pitch (Dec 25–Jan 2) — not started.
- Demo video: not started. Upload method decided: GitHub Pages direct
  link (fallback: user's YouTube Unlisted if the form rejects it).
- Repo creation / GitHub Pages: parent room, browser only — not this build.
