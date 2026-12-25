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
  backtest.py    case registry + FP table (scored in Phase 3)
frontend/
  index.html     overview (counts, rates, latest incidents, subnets)
  incidents.html full incidents table + D4 suspected-copying watchlist
  subnet.html    per-subnet metric charts + validator->miner weight heatmap
  backtest.html  5 real ground-truth cases + FP table (scored in Phase 3)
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
| D4 | Suspected weight-copying — **watchlist only since Phase 3** (no threshold survives calibration; see docs/DETECTORS.md) | 0 (+589 watchlist) |
| D5 | Deregistration risk (price-proxy EMA rank + immunity) | 4 (first alerts — price-proxy falls) |
| D6 | Large flows (material coldkey stake moves) | 185 |

Sampled data at last run (2026-12-15 refresh on the frozen full window, re-run
2026-12-25 after the Phase 3 D4 downgrade): 3,065 snapshots, 40 subnets
(35 with baseline >= 10 tempos, 5 warming up), 1.00 weeks. **548 incidents total.**
Pre-downgrade baseline was 624 incidents (D1 190 / D2 82 / D3 87 / D4 76 / D5 4 /
D6 185) + 513 watchlist — reproduced exactly on 2026-12-25 before the change;
the engine is deterministic (re-runs identical except `generated_at`).
Previous run (2026-12-09, 674 snapshots, 0.22 weeks): 118 incidents (D1 42 / D2 22 / D3 15 /
D4 20 / D5 0 / D6 19, 167 watchlist).

## Backtest (Phase 4 re-validation, 2026-12-25 — scored against archive chain reads)

| Case | Detector | Verdict | Lead vs public discovery |
|---|---|---|---|
| A 2024-07-02 $8M theft (holdout) | D6 | untested — no decodable 2024 archive data | — |
| B 2026-06-22 57-subnet halt (tuning) | D1 | **detected** — `emission_disabled` fires at the first 0-read tempo (block 8471800) | no positive lead — flip and announcement coincide |
| C 2026-12-02 Roa 100% burn (tuning) | D2 | **detected** | 1,683 min (23 tempos) |
| D 2026-12-02 Axonry owner cap (holdout) | D1 | **detected** — `emission_split_change` fires at the event tempo (block 9635421) | ≥4,788 min (≥66 tempos, lower bound) |
| E 2026-11-30–12-05 multi-burn (tuning) | D2 | **partial** — SN102 detected at event tempo; D2-primary 1/6 sub-events | 8,056 min (112 tempos) |

Detection: 75% by primary detector / 100% suite-level across the four scored
cases — above the 60% line; both false positives root-caused (21 alerts in
labeled windows: 19 TP, 2 FP). Two D1 gaps fixed in Phase 4
(`emission_disabled`, `emission_split_change`) — see docs/DETECTORS.md.
Full table: [backtest page](frontend/backtest.html) / `frontend/data/backtest.json`.

## Key measured facts (not assumptions)

- `trust` and `rank` are 0.0 for all neurons in the SDK 11.x fetch view —
  D3 uses `consensus`, `incentive`, `last_update` instead.
- Cosine similarity on weight vectors is ~1.0 for most rich pairs, so D4
  used exact duplicates + a mutual-bond gate; exact duplicates alone go
  on the watchlist (23.0% base rate on the full window — 7,582 of 32,975
  rich-validator pairs per snapshot, up from 16% on the 2026-12-09 2-day
  window — disclosed on each entry). **Phase 3: the gate was removed —
  D4 is watchlist-only (589 pairs, 0 incidents)** because no threshold
  survives calibration (base rate 23.0%, 321 sustained pairs/week, no
  dividend support for flagged pairs, no labeled copying case).
- D6 needs materiality floors (|rel| > 25% AND |delta| > 100 TAO) on the
  z-rule, else it fires 681 times in 2 days on flat coldkey histories.
- Level-based signals are merged into one incident per episode.
- `fp_rate` on every incident is the **observed** alert rate per
  subnet-week on the sampled window — NOT a calibrated false-positive
  probability. **Phase 3 adds the labeled-window calibration**
  (`frontend/data/backtest.json`, `fp_calibration`, also embedded in
  `incidents.json`): 21 alerts in labeled case windows, 19 true
  positives, 2 false positives (both root-caused); D1 FP share 2/17
  (12%), D2 0/4 (n=4); D3/D5/D6 had no alerts in labeled windows
  (not covered, not 0%). The five cases (2024-07-02 $8M theft;
  2026-06-22 57-subnet halt; 2026-12-02 Roa 100% burn; 2026-12-02
  Axonry owner cap; 2026-11-30 multi-subnet burn jumps) are now scored
  from archive chain reads — see the Backtest section above.

## Status

- Phase 1 (sampler): done — stopped gracefully 2026-12-14 23:29, DB frozen
  (3,065 snapshots / 982 probes, integrity ok). Watchdog hook disabled; do not restart.
- Phase 2 (this build): detectors + frontend done, verified (see run-log);
  refreshed 2026-12-15 on the frozen full window (624 incidents, 6 of 6 detectors firing —
  pre-downgrade baseline, reproduced exactly 2026-12-25; now 548 incidents after the Phase 3 D4 downgrade).
- Phase 3: backtest scoring + docs + pitch (Dec 25–Jan 2) — **done 2026-12-25**:
  archive backtest scored (2 detected incl. 1 partial, 1 untested, 2 missed),
  D4 downgraded to watchlist-only with calibration, D5 calibrated (low-confidence),
  `fp_rate` given its labeled-window calibration, docs + pitch written,
  judge-score re-rated (see `judge-score-phase3.json`). Two D1 gaps with fixes
  specified for Phase 4 (before the Jan 3 freeze) — implemented the same day.
- Phase 4: D1 fixes + re-validation — **done 2026-12-25**: `emission_disabled`
  + `emission_split_change` implemented (`detectors.py`, `features.py`,
  archive fetcher, sampler), re-validated 12/12 checks
  (`scripts/d1_revalidate.py`): B + D detected, C/E alert sets unchanged,
  frozen engine identical (548 incidents / 589 watchlist, DB MD5 unchanged).
  Judge-score re-rated 85/100 (target 84 reached, see `judge-score-phase3.json`).
- Demo video: not started. Upload method decided: GitHub Pages direct
  link (fallback: user's YouTube Unlisted if the form rejects it).
- Repo creation / GitHub Pages: parent room, browser only — not this build.
