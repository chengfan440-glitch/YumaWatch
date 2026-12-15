# YumaWatch — detectors

Six detector classes (D1–D6), all rule-based (thresholds / z-scores /
cross-validator similarity), no ML. Every incident carries: subnet,
subnet_name, tempo_index, block, sampled_at, detector, sub_signal,
severity, title, deviation, reason, fp_rate, fp_basis, evidence, id.
`fp_rate` is the **observed** alert rate per subnet-week on the sampled
window — NOT a calibrated false-positive probability. Calibration against
the five labeled backtest cases is Phase 3 (Dec 25–Jan 2).

Baseline rule: a subnet needs >=10 tempo points (MIN_POINTS) before any
detector fires on it; below that it is "warming up". Baselines are rolling
(trailing median/MAD, EMA span 10). Level-based signals are merged into one
incident per episode (maximal run of consecutive tempos) so a persistent
state does not spam one row per tempo.

All counts below are measured on the 2026-12-15 refresh: 3,065 snapshots,
40 subnets (35 with baseline), 1.00 weeks. 624 incidents total, 513 D4
watchlist entries. The previous run (2026-12-09: 674 snapshots, 36 subnets,
24 with baseline, 0.22 weeks) had 118 incidents and 167 watchlist entries;
Dec 9 numbers are quoted as history where a comparison matters. Thresholds
were NOT re-tuned in the refresh — calibration is Phase 3 (Dec 25–Jan 2).

## D1 — Emission jump (190 incidents, 5.432 / subnet-week)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `halt` | per-block emission 0, or -50% vs trailing median | critical | 0 |
| `owner_share_jump` | owner share of emission +5pp in one tempo | warning | 26 |
| `miner_emission_moves` | >=3 established miners (prev emission > 1 TAO/tempo) move \|d\| > 25% in one tempo | warning/critical | 164 (24 critical) |

Why per-neuron, not subnet-total: subnet-total per-block emission is
perfectly flat tempo-to-tempo (max relative change 0.0000 over 638
transitions on the 2026-12-09 window), so a total-based trigger can never fire. The real signal is
in the distribution: owners taking a bigger share (Axonry hit the 33%
owner cap on 2026-12-02, per-UID emission -9.46%) and established miners'
emission moving sharply (new earners from ~0 do not count — the >1 TAO
floor excludes dust-to-real artifacts, e.g. a neuron going from ~0 to
5.11 TAO/tempo is not an established-miner move). `miner_emission_moves`
dominates D1 on the full window (164 of 190) and is concentrated: SN44
alone has 67, SN50 29, SN51 20. No `halt` fired in either window — no
sampled subnet's per-block emission went to zero. D1's observed rate fell
7.93 -> 5.43 per subnet-week from Dec 9 to Dec 15: the first 2 days
(Dec 7–9) were unusually eventful; the later 5 days were calmer per tempo.

## D2 — Miner burn (82 incidents, 2.344 / subnet-week)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `burn_jump` | miner_share falls > 0.20 in one tempo (prev share > 0.01) | warning | 38 |
| `miner_share_collapse` | miner_share -50% vs trailing median (baseline > 0.01) | warning | 38 |
| `persistent_high_burn` | min_burn >= 0.9 sustained across the window | info | 5 (SN57, SN52, SN26, SN16, SN40) |
| `min_burn_change` | min_burn hyperparameter changes between tempos | warning | 1 (SN47 0.10 -> 0.25 on 2026-12-14) |

Measured deviations from the design draft (documented, not hidden):

- `miner_share` is computed **without** an `active` filter: neurons with
  emission_rao > 0 routinely have `active=False` in this SDK view (e.g.
  SN8 uid 167: incentive 0.142, emission 25.56 TAO/tempo, last_update
  ~74k blocks old). With the filter, miner share is 0 for 622/674
  snapshots on the 2026-12-09 window and the detector is blind.
- The design's absolute "burn_share > 50%" trigger is **dropped**:
  burn_share is ~1.0 structurally for most subnets, so it would fire
  always. Only jumps count.
- The cleaner burn signal is the `min_burn` hyperparameter: SN57
  min_burn = 0.99 (the Roa 100% burn case, still live in-window), SN50
  min_burn = 0, most others 0.0005. On the Dec 9 window no min_burn
  change occurred for any subnet; on the full window exactly one did —
  SN47 0.10 -> 0.25 on 2026-12-14, caught as a `min_burn_change` incident.

## D3 — Consensus / trust anomalies (87 incidents, 2.487 / subnet-week)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `mean_consensus_drop` | mean validator consensus -50% vs trailing median (baseline > 0.01) | warning | 40 |
| `stale_validators` | >10% of validators with last_update > 1500 blocks old | warning/critical | 43 (30 critical) |
| `consensus_participation_drop` | validators with consensus > 0 fall >50% in one tempo | warning | 3 |
| `consensus_to_zero` | a validator's consensus goes to exactly 0 | warning | 1 |

`trust` and `rank` are 0.0 for **all 8,675 neurons** in the SDK 11.x
fetch view (2026-12-09 count), so the design's VTrust-drop signal cannot use them. D3 is
re-based on `consensus` (16.2% of validators > 0), `incentive`,
`dividends`, and `last_update` staleness. Real in-window signal (Dec 9):
SN50 mean consensus drifted 0.0283 -> 0.0083 (-71%). Structural note: SN57
has exactly 1 validator with consensus always 0 (Null-consensus subnet)
— a structural condition, reported as such, not an anomaly event.
Level-based signals are merged into one incident per episode: the longest
`stale_validators` episode on the full window ran 140 consecutive tempos
(one subnet persistently stale, reported once with the episode length in
the evidence, not 140 rows).

## D4 — Suspected weight-copying (76 incidents, 2.173 / subnet-week; 513 watchlist)

Wording is ALWAYS "suspected", never an accusation. Severity warning only.

| sub-signal | trigger | severity |
|---|---|---|
| `exact_duplicate_weights` | two rich validators (>=10 nonzero weight edges) set byte-identical weight vectors for >=3 consecutive tempos, AND mutual bond edges | warning |
| `lagged_exact_duplicate` | B(t) == A(t-1) for >=2 consecutive tempos (both sides moved), AND mutual bond edges | warning |

**Why the mutual-bond gate (the D4 decision).** Cosine similarity is
non-discriminative on this data: even after filtering to rich validators
and excluding each vector's top-3 miners, max-sim per snapshot has median
1.000 and p90 1.000 (2026-12-09 measurement); 14,328 of 27,319 checked
pairs were exact duplicates on that window, mostly degenerate
single-edge validators (median 1 edge). Among rich validators (>=10
nonzero edges), 1,201 of 7,508 pairs were exact duplicates on Dec 9
(16%); recomputed on the full 1.00-week window the rate is **23.0%
(7,582 of 32,975 rich-validator pairs per snapshot)**.
Yuma consensus makes honest validators' weights converge, so similarity
alone cannot separate copying from agreement. The design's 0.95 cosine
threshold was abandoned as meaningless.

The honest calibration, per the design's fallback: an exact duplicate
alone goes on the **watchlist** (513 entries on the full window, with the
base rate disclosed on each), and only pairs that ALSO have mutual bond
edges — each validator bonds the other's uid, the collusion-ring
signature — become incidents (76 on the full window: 60
`exact_duplicate_weights`, 16 `lagged_exact_duplicate`). A lagged copy
additionally requires both sides to have moved (copier changed its vector
this tempo to the source's old one, source moved on); without that,
staggered updates between honest validators sharing a formula fire
constantly (132 unfiltered lagged pairs -> 1 incident + 103 watchlist
after gating, on the Dec 9 window).

**Bug fixed during calibration:** exact-duplicate runs were first keyed
by (pair, vector), which broke every run at length 1–2 whenever the
shared vector changed — 0 incidents while lagged fired 132 times. Runs
are now keyed by pair only (the pair staying identical is the signal,
even as the shared vector changes).

## D5 — Deregistration risk (4 incidents in this window — first alerts)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `price_ema_bottom_rank` | price-proxy EMA rank bottom-3 AND EMA down >10% vs early window (critical if a new subnet registered) | critical/warning | 0 |
| `price_ema_fall` | price-proxy EMA down >20% vs early window, any rank | warning | 4 |
| `immunity_countdown` | immunity remaining < 50,400 blocks (~7 days) AND rank <= 5 | warning | 0 |

**Price-proxy choice (the D5 decision): option (a), subnet-aggregate
ratio.** The median-of-neurons tao/alpha ratio is 0.0 for most subnets
(SN8, SN74, SN50 all 0.0000); the aggregate ratio (sum tao_stake /
sum alpha_stake) is stable (CV 0.3%–1.4% on established subnets, 6% on
SN57; SN57 drifted 232 -> 196 over 2 days, -15%). No price data source
was invented — the proxy is computed from the same metagraph snapshots
and is documented as a proxy.

**Why 4 incidents now (and 0 on Dec 9):** D5 is evaluated once per subnet
at the final tempo, so the longer window is what let the falls accumulate
past the 20% line. All four are `price_ema_fall` warnings:

| subnet | price-proxy EMA fall vs early window | EMA rank (1 = lowest) |
|---|---|---|
| SN57 Roa | -46.7% | 35/35 (highest EMA level — fell the most, still top-ranked) |
| SN26 Pocket | -24.3% | 32/35 |
| SN16 bitads | -27.4% | 31/35 |
| SN47 Optia | -20.2% | 34/35 |

No `price_ema_bottom_rank` fired: none of the four is bottom-3 by EMA
*level* (rank is by level, 1 = lowest), so the bottom-rank trigger —
which needs both a bottom-3 level AND a >10% fall — correctly did not
fire. No `immunity_countdown` fired: every sampled subnet's immunity
expired long ago (immunity_remaining < 0 everywhere). New registrations
did happen in-window (probe subnet count rose; SN60/63/70/71/85 are the
new subnets, still warming up with <10 tempos), so the pressure side of
the D5 story is real — but the bottom-rank condition was not met. On
Dec 9 the same check found 0 because over 2 days the largest fall was
SN57 at -15%, below the 20% line. The price proxy remains a stake ratio,
not a market price; whether a -20–47% proxy fall predicts real
deregistration risk is a Phase 3 calibration question, not a claim made
here.

## D6 — Large flows (185 incidents, 5.289 / subnet-week)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `coldkey_flow` | per-coldkey total-stake tempo delta: robust \|z\| > 4 vs the coldkey's own trailing deltas AND \|rel\| > 25% AND \|delta\| > 100 TAO; or \|delta\| > 5% of the subnet's total stake | warning (critical on the 5% rule) | 185 (2 critical) |

Floors (prev stake > 10 TAO, |delta| > 1 TAO) exclude dust and new
registrations. **Materiality floors on the z-rule are the D6 fix:**
without them, any move on a flat coldkey history scores |z| >> 4
(measured z p50 6.8, max 6,885 on raw relative deltas) and D6 fired
681 times in 2 days. With |rel| > 0.25 AND |delta| > 100 TAO, it fires
19 times on the Dec 9 window — real flows, e.g. SN49 coldkey 160 -> 575 TAO (+259%),
SN17 coldkey 1,388 -> 3,159 TAO (+128%, |delta| = 1,771 TAO). The 5%
absolute rule fired 0 times on the Dec 9 window (subnet total stakes are large); it stays
as the critical-tier rule for whale-scale moves.

**Full-window behaviour (2026-12-15): 185 incidents, rate 5.289 / subnet-week
(up from 3.59 on Dec 9).** The count grew 9.7x while the sampled
denominator (subnets x weeks) grew 6.6x — the extra ~1.5x is a genuine
rate rise, not a bug, and the mechanism is visible in the code: the
z-rule needs >= 10 trailing deltas per coldkey (`MIN_POINTS`) before it
evaluates at all, so on the 2-day window the z-branch was largely
dormant and only the 5% rule could fire early; on the 7-day window the
branch is active for most coldkeys. Thresholds were NOT re-tuned — this
is recorded as a Phase 3 calibration question (does the z-rule need a
MAD floor or a longer minimum history as histories lengthen?).
What the 185 look like: median |delta| 201 TAO, median |rel| 100%
(mostly a coldkey fully entering or exiting a subnet in one tempo);
spread evenly across all 7 days (18–31/day, no single-day burst);
concentrated in SN41 (41), SN50 (32), SN55 (29), SN44 (28), SN46 (20).
The 5% absolute rule fired exactly twice, both critical, both on SN4 on
2026-12-13 09:20 UTC: coldkey `5Fsaw8RJ1ptA…` 2,198,305 -> 1,905,035 TAO
(-293,270 TAO, -13%) and coldkey `5DywxdtESjsk…` 470,918 -> 764,358 TAO
(+293,440 TAO, +62%) in the same tempo — the same ~293k TAO moving
between two coldkeys, i.e. one whale-scale transfer caught at tempo
scale.

## Honest limitations

- 1.00-week window: fp_rates are observed rates, not calibrated
  probabilities. Calibration vs the five labeled cases is Phase 3.
- D2 miner-burn is a proxy (miner_share + min_burn), not a direct burn
  measurement; D6 catches tempo-scale flows, not minute-scale ones.
- D5's price proxy is a stake ratio, not a market price.
- D4 cannot prove copying from this data — only flag sustained exact
  duplication with a collusion marker, worded "suspected".
- Sampling is per-tempo (~72 min), so sub-tempo events are invisible.
- D6's z-rule gets more sensitive as coldkey histories lengthen (the
  >= 10-trailing-delta gate activates on the 7-day window); whether it
  needs a MAD floor is a Phase 3 calibration question — thresholds were
  deliberately not re-tuned in this refresh.
