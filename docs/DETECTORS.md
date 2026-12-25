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
40 subnets (35 with baseline), 1.00 weeks. **548 incidents total, 589 D4
watchlist entries (Phase 3, 2026-12-25: D4 downgraded to watchlist-only,
so D4 contributes 0 incidents; the pre-downgrade run was 624 incidents +
513 watchlist, reproduced exactly before the change).** The previous run
(2026-12-09: 674 snapshots, 36 subnets, 24 with baseline, 0.22 weeks) had
118 incidents and 167 watchlist entries; Dec 9 numbers are quoted as
history where a comparison matters. Thresholds were NOT re-tuned in the
refresh — calibration was done in Phase 3 (Dec 25), documented below.

## Phase 3 backtest (2026-12-25, archive chain reads)

Five real cases scored against archive metagraphs (bittensor SDK 11.3.17,
official archive WSS + OnFinality public archive WSS; block→time
calibrated at 12.002 s/block anchor-to-tip; raw reads in
`backtest-archive/raw/*.json`). Tuning set B/C/E, holdout set A/D.

| Case | Detector | Verdict | Lead vs public discovery | FP in window |
|---|---|---|---|---|
| A 2024-07-02 $8M theft (holdout) | D6 | **untested** — 2024 runtime has no metagraph runtime API; theft is a balance-transfer event, not a metagraph event | — | 0 |
| B 2026-06-22 57-subnet halt (tuning) | D1 | **detected** — `emission_disabled` (Phase 4 fix) fires at the first 0-read tempo, block 8471800, for SN95 + SN118 | no positive lead — flip and announcement coincide (Jun 22 ~16:26 UTC) | 1 (secondary) |
| C 2026-12-02 Roa 100% burn (tuning) | D2 | **detected** — min_burn 0.0005→0.99 + persistent state at event tempo | 1,683 min (23 tempos) | 1 (artifact, root-caused) |
| D 2026-12-02 Axonry owner cap (holdout) | D1 | **detected** — `emission_split_change` (Phase 4 fix) fires at the event tempo, block 9635421, owner +7pp | ≥4,788 min (≥66 tempos, lower bound) | 0 |
| E 2026-11-30–12-05 multi-burn (tuning) | D2 | **partial** — SN102 detected at event tempo; D2-primary 1/6 sub-events; suite-level (D1+D2) 4/6 | 8,056 min (112 tempos, SN102) | 0 |

Detection rates (Phase 4 re-validation, 2026-12-25): primary-detector
case rate 3/4 scored cases (75%); suite-level 4/4 (100%). Tuning set
3/3 suite-level; holdout 1/1 tested. Labeled-window FP accounting:
21 alerts, 19 TP, 2 FP (both root-caused). Kill-line check (plan.md §5):
detection is above the 60% line on every measure, so condition (b) does
not trigger; the two D1 mechanism gaps were implemented and re-validated
in Phase 4 (12/12 checks, `scripts/d1_revalidate.py`). Full scoring:
`frontend/data/backtest.json`; method: `docs/ARCHITECTURE.md` §Backtest.

## D1 — Emission jump (190 incidents, 5.432 / subnet-week)

| sub-signal | trigger | severity | 2026-12-15 |
|---|---|---|---|
| `halt` | per-block emission 0, or -50% vs trailing median | critical | 0 |
| `owner_share_jump` | owner share of emission +5pp in one tempo | warning | 26 |
| `miner_emission_moves` | >=3 established miners (prev emission > 1 TAO/tempo) move \|d\| > 25% in one tempo | warning/critical | 164 (24 critical) |
| `emission_disabled` | `subnet_emission_enabled` 1→0 in one tempo | critical | 0* |
| `emission_split_change` | owner/validator/miner split (from `subnet_emission_weights`) moves >5pp in one tempo | warning | 0* |

\* 0 on the frozen 2026-12-15 window: the two fields were first captured
2026-12-25, after the frozen week, so every frozen snapshot carries None
and both rules skip. They fire on the archive backtest cases (B: once per
halted subnet at block 8471800; D: once at block 9635421).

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

**Phase 3 backtest: two D1 mechanism gaps (both with the event confirmed
on-chain and the detector blind).** (1) Case B: the Jun 2026 halt was
implemented as `subnet_emission_enabled` 1→0 (SN95/SN118, flips between
Jun 22 and Jun 24; per-neuron emission stays 296.02 alpha/tempo, miner
share 0.000 throughout) — no detector reads the flag, so D1's `halt`
rule cannot fire. (2) Case D (holdout): Axonry's split moved owner
0.26→0.33 (per-UID total 266.40→241.20 alpha/tempo, −9.46% — TAO
Observer's numbers to the digit) while per-miner moves were −9.46% each
(< 25% threshold) and `owner_share` (owner *neuron's* emission, ~0.27,
flat) does not measure the split. **Fixes IMPLEMENTED in Phase 4
(2026-12-25), re-validated 12/12 (`scripts/d1_revalidate.py`) — the
thresholds were the specified values, not fitted to the holdout cases:**
new sub-signal `emission_disabled` — `subnet_emission_enabled` 1→0 in
one tempo → critical; new sub-signal `emission_split_change` — the
owner/validator/miner split (from `subnet_emission_weights`) moves >5pp
in one tempo → warning, with the split values in evidence. Both read
fields the SDK exposes at a pinned block. Re-validation: B fires once
per halted subnet (SN95 + SN118, block 8471800); D fires once at the
event tempo (block 9635421, owner +7pp); C/E alert sets identical (no
regression); the frozen engine run is identical (548 incidents /
589 watchlist, DB MD5 unchanged). The sampler and the archive fetcher
now capture both fields for every subnet, so the rules are live for new
data. B is honestly reported with no positive lead (the flag flip and
the public announcement coincide); D's lead is ≥4,788 min (≥66 tempos,
lower bound — the TAO Observer library entry carries a date, not a
time).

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

**Phase 3 backtest (cases C + E).** Case C detected: min_burn
0.0005→0.99 (in place by Nov 30 09:47, ≥2.5 days before the first burned
emission) + persistent-high-burn state at the event tempo; lead 1,683
min vs the TAO Observer publication. Case E partial: headline SN102
detected by `burn_jump` at the event tempo (miner_share 0.371→0.000,
+37pp burn, Nov 30 12:27, 9.6 min after Taosis' 12:18 event time; D1
also fires), but D2-primary sub-event rate is 1/6 — SN71/SN81/SN2 show
D1 signals but no D2 `burn_jump` (their burn was already 88–95% by the
miner-share definition before the event, so the absolute +20pp jump
never triggers), and SN70/SN49 show no change at all in-window.
**Definition gap (flagged, not hidden):** Taosis' published burn%
baseline (e.g. SN102 "was 25%") is not reproduced by the miner-share
definition (63% at the nearest pre-event chain read). Taosis' burn% is
apparently not `1 − miner_share` — it likely reflects pool/TAO-flow
accounting ("at 100% burned, no new τ flows into the pool"). Until that
formula is established, D2's burn_share stays as defined here (an
independently meaningful quantity: the miners' slice of the per-UID
emission vector), and E is scored partial. Also note the sampling caveat:
`miner_share_collapse` needs ≥10 baseline points, so on the sparse
3–4-block archive series it cannot fire (SN2's miner_share → 0.000
would have fired it in a dense per-tempo series); `burn_jump` (no
baseline gate) is the fairly-testable signal on sparse archive data.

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

## D4 — Suspected weight-copying (0 incidents — WATCHLIST ONLY since Phase 3; 589 watchlist entries)

Wording is ALWAYS "suspected", never an accusation. D4 never alerts.

| watchlist entry | trigger | severity |
|---|---|---|
| `exact_duplicate_weights` | two rich validators (>=10 nonzero weight edges) set byte-identical weight vectors for >=3 consecutive tempos | list only |
| `lagged_exact_duplicate` | B(t) == A(t-1) for >=2 consecutive tempos (both sides moved) | list only |

**Why the mutual-bond gate was REMOVED (the Phase 3 downgrade decision,
2026-12-25, per plan.md §6 / phase2-design.md §4 fallback).** Cosine similarity is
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

The honest calibration, per the design's fallback (the Phase 2 gate,
before the Phase 3 downgrade below): an exact duplicate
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

**That gate is now removed, and D4 alerts nothing.** The Phase 3
calibration (scripts/calibrate_d4_d5.py, scripts/d4_dividend_check.py,
frozen DB, 2026-12-25) found: 321 pairs sustain >=3 tempos in one week
(long runs are normal — weights are sticky; run lengths reach 141
tempos); only 60/321 sustained runs (18.7%) have mutual bonds; and the
flagged pairs do NOT systematically earn higher dividends — median
flagged-pair mean-dividend / subnet-median-dividend = 0.00, 53 of 76
below the median — so the mutual-bond gate has no independent support
(the theory says copiers earn *more*). No labeled weight-copying case
exists anywhere in the case set to validate any threshold against, and
every stricter gate inventable from this data (longer runs, static
vectors — 62/321 runs never change their shared vector) is equally
consistent with honest convergence or stale validators. Picking one
would be threshold-shopping without labels. So per the design fallback,
D4 is a **suspected list, never an alert**: all 589 sustained pairs
(76 formerly incidents + 513 watchlist — exact-duplicate runs plus
lagged-duplicate runs) are listed for human review
with the 23.0% base rate on each entry, and the engine reports 0 D4
incidents. Five of six detectors still alert; the D4 list remains a
published deliverable (frontend watchlist table), and the downgrade is
what the kill line counts: detectors able to run = 5 alerting + 1 list,
not ≤2.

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
did happen in-window (probe subnet count rose 135 → 139; the new
registry slots are netuids 135–138 — the previously noted "SN60/63/70/
71/85 are the new subnets" was wrong: those five only entered the Top-20
sampling rotation late and are warming up with <10 tempos), so the
pressure side of the D5 story is real — but the bottom-rank condition was
not met. On Dec 9 the same check found 0 because over 2 days the largest
fall was SN57 at -15%, below the 20% line. The price proxy remains a
stake ratio, not a market price; whether a -20–47% proxy fall predicts
real deregistration risk is a Phase 3 calibration question, not a claim
made here.

**Phase 3 calibration (2026-12-25): threshold unchanged, confidence
downgraded to low.** (1) The four flagged subnets are exactly the
noisiest proxies in-window: price-proxy CV (std/mean) SN57 0.188, SN16
0.178, SN26 0.091, SN47 0.065 vs a 0.006 median over 35 subnets — the
proxy is unstable precisely where it fires (SN57 is a newborn subnet
with tiny alpha stake, so the tao/alpha ratio jumps). The -20–47% EMA
falls are therefore low-confidence signals, not measurements. (2) Zero
deregistration events occurred in-window to validate against: 4 new
subnets registered (netuids 135–138) and **none** disappeared — new
registrations took free slots after the cap raise to 160, so nothing was
pruned and the deregistration rule never bit. D5 has no validated
positive. (3) The real deregistration rule keys on the *market* EMA
price (Taostats dTAO pool), not this stake ratio — using the market price
needs a Taostats API key (registration), which Phase 3 did not do. So:
D5 keeps its -20% EMA-fall rule and warning-only severity, but its
incidents are documented as low-confidence watch flags, its fp is
uncalibrated (no alerts in any labeled case window), and the docs state
plainly that D5 does not predict deregistration — it flags "near the
line + falling proxy". Market-price D5 is a Phase 4 extension.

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

**Phase 3 backtest: case A (the D6 case) is UNTESTED, not missed.**
The 2024-07-02 theft cannot be scored from archive data with the tools
available: SDK 11.3.17 cannot decode 2024-07 blocks
(`SubnetInfoRuntimeApi.get_metagraph` not in the 2024 runtime registry),
and the theft is a balance-transfer event while D6 reads per-tempo
coldkey *stake* — the two are different quantities, so even a decoded
metagraph would not show the drain. Taostats metagraph-history needs an
API key (registration) and was not used. D6 therefore has no labeled
validation either way; its evidence remains the in-window whale transfer
above (a real tempo-scale flow, caught with the same rules). Scoring a
transfer detector needs a transfer feed (balances/transfers by block),
which is a documented Phase 4 extension, not something to fake from
metagraph data.

## Calibrated false-positive rates (Phase 3, 2026-12-25)

`fp_rate` on every incident is still the **observed** alert rate per
subnet-week on the sampled window — that number is measured and stays.
What Phase 3 adds is the labeled-window calibration in
`frontend/data/backtest.json` (`fp_calibration`, embedded in
`incidents.json` too): 21 alerts fired inside the five labeled case
windows, 19 true positives, 2 false positives (both root-caused: the
Roa single-coldkey owner_share artifact, and a secondary post-halt
emission move on SN118). Per detector: D1 FP share 2/17 (12%); D2 0/4
(n=4 — wide uncertainty); D3/D5/D6 had no alerts in any labeled window,
so they are "not covered", never 0%. These are small-n estimates,
reported with n. The observed per-subnet-week rates remain the
denominator context (D1 5.432, D2 2.344, D3 2.487, D5 0.114, D6 5.289;
D4 has no incident rate — watchlist-only).

## Honest limitations

- 1.00-week window: fp_rates are observed rates, not calibrated
  probabilities; the labeled-window calibration (21 alerts, 19 TP, 2 FP)
  is in `backtest.json`, with n stated and D3/D5/D6 uncovered.
- D2 miner-burn is a proxy (miner_share + min_burn), not a direct burn
  measurement; its burn% definition does not reproduce Taosis' published
  burn% baselines (see D2 section) — a flagged follow-up.
- D5's price proxy is a stake ratio, not a market price; its 4 incidents
  are low-confidence (noisiest proxies in-window) and no deregistration
  occurred in-window to validate against.
- D4 cannot prove copying from this data — it is now a watchlist, not
  alerts, because no threshold survives calibration (see D4 section).
- D1 was blind to two real mechanisms found by the backtest: emission-split
  changes (Axonry) and the `subnet_emission_enabled` flag (Jun 2026 halt).
  Both are fixed in Phase 4 (see D1 section) and now detected on
  re-validation; the flag rule fires only on a True→False transition, and
  the split rule only when both tempos carry the split.
- D6 catches tempo-scale flows, not minute-scale ones, and its case (the
  2024 theft) is untested — no 2024 archive data is decodable.
- Sampling is per-tempo (~72 min), so sub-tempo events are invisible.
- D6's z-rule gets more sensitive as coldkey histories lengthen (the
  >= 10-trailing-delta gate activates on the 7-day window); whether it
  needs a MAD floor is a Phase 3 calibration question — thresholds were
  deliberately not re-tuned in this refresh.
