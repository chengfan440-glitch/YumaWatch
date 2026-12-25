# YumaWatch — short pitch (GTM summary)

**One line:** YumaWatch watches Bittensor subnets for you — free, open-source,
self-hosted anomaly detection that tells you *what changed, by how much, and
why it matters*, instead of another dashboard that only tells you today's score.

## The problem (real, dated, costed)

- **2024-07-02:** a $8M wallet drain was spotted 20 minutes after it started;
  the chain then halted for ~35 hours. Nobody was watching transfer volume.
- **2026-06-22:** 57 subnets lost their emissions overnight; active subnets
  (SN95, SN118) were caught in the cleanup with no warning.
- **2026-12-02:** Roa (SN57) burned 100% of miner emission — miners earned
  ~nothing for 27.6 hours — and the news only arrived days later.
- **2026-12-02:** Axonry moved its owner share to the 33% cap; every other
  participant's per-tempo emission fell 9.46% in one tempo, with no alert
  anywhere.

Subnet operators and stakers find out days late, from blog posts. The tools
that exist give static scores (SubnetRadar, Bitfolio, SubnetAIQ), single
signals (Taosis: miner burn only), or post-hoc analysis (TAO Observer).
Nobody ships a *multi-signal, explainable, backtested* alert stream.
Taostats' own portfolio alerts are still "coming soon".

## The product

Six rule-based detectors over public metagraph state, once per subnet tempo
(~72 min), no TAO, no wallet, no chain writes:

| Detector | Watches | Evidence on real data |
|---|---|---|
| D1 Emission jump | halts, owner-share jumps, miner emission moves, emission flag + split changes | Axonry −9.46% confirmed on-chain to the digit; case D now detected by the new `emission_split_change` signal (lead ≥4,788 min), case B by `emission_disabled` |
| D2 Miner burn | burn jumps, share collapse, persistent 100% burn | Roa SN57 detected at the event tempo, 1,683 min before publication |
| D3 Consensus / trust | consensus drops, stale validators | 87 incidents in one week of real data |
| D4 Suspected weight-copying | sustained exact-duplicate weight vectors | watchlist-only (589 pairs) — downgraded honestly: no threshold survives calibration |
| D5 Deregistration risk | price-proxy EMA rank + immunity | 4 first warnings; documented low-confidence (proxy, not market price) |
| D6 Large flows | material coldkey stake moves | caught a ~293k TAO whale move between two coldkeys in one tempo |

Every alert carries the deviation, the reason, and the detector's measured
alert rate — plus a labeled-window false-positive calibration (21 alerts in
labeled case windows: 19 true positives, 2 false positives, both
root-caused). Numbers are in `frontend/data/backtest.json`; nothing is
claimed without a chain read behind it.

## Who it is for

- **Subnet operators** — get paged when your emission split, burn setting,
  or consensus moves, instead of reading about it in a newsletter.
- **Stakers / delegators** — see which subnets are quietly burning miner
  rewards or sliding toward deregistration before you stake, not after.
- **Validators** — watch your own stale share and consensus participation
  against the subnet, with the evidence attached.

## Why free and open source

The data is public (the chain), the rules are public (thresholds + z-scores
in `detectors/`), and the value is in running it yourself: `python3
detectors/engine.py`, one command, stdlib only, deterministic on the frozen
sample DB (548 incidents, 589 watchlist pairs, re-runs identical). Self-host
it on your own schedule — no account, no key, no vendor lock-in, no fee.
That is the GTM: the tool earns trust by being checkable, and adoption by
being free.

## What is honest about it (and what is next)

- Backtest detection is 75% by primary detector / 100% suite-level across
  the four scored cases — above the 60% line. The two real D1 gaps found
  in Phase 3 (emission-split changes, the emission-enabled flag) were
  implemented and re-validated in Phase 4 (Dec 25): B detected,
  D detected (lead ≥4,788 min). B's lead is honestly zero — the flag flip
  and the public announcement coincide. Case A (the 2024 theft) is
  untested: no 2024 archive data is decodable with the available SDK.
- D4 does not pretend to prove copying; D5 does not pretend its proxy is a
  market price; D6 does not pretend to catch minute-scale moves.
- Next: a market-price D5 (Taostats pool data), and a transfer feed so the
  2024 theft case becomes testable.

## Links

- Code + docs: this repo (`README.md`, `docs/ARCHITECTURE.md`,
  `docs/DETECTORS.md` — including the full backtest table and the FP
  calibration).
- Live demo (static site): GitHub Pages link goes here on publish.
- Backtest data: `frontend/data/backtest.json` (5 cases, tuning/holdout
  split, per-case verdicts, lead times, FP counts).
