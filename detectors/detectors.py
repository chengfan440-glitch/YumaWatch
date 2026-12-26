"""YumaWatch detectors D1-D6. Pure functions over per-subnet feature series.

Every detector returns a list of incident dicts. Incident fields (per
phase2-design.md §4): subnet, subnet_name, tempo_index, block,
sampled_at, detector, sub_signal, severity, title, deviation, reason,
fp_rate, fp_basis, evidence. `fp_rate` is filled in by engine.py
(observed alerts per subnet-week in the sampled window); detectors
leave it None.

Calibration status (measured 2026-12-09 on 674 snapshots / 36 subnets,
see docs/DETECTORS.md for the numbers):
- trust/rank are 0.0 for every neuron in this SDK view: D3 does NOT use
  them; it uses consensus, incentive, last_update.
- Subnet-total per-block emission is flat (max tempo-to-tempo rel.
  change 0.0000), so D1 tracks per-neuron emission moves and the owner
  share, not the subnet total (total-to-zero is kept as a halt rule).
- miner_share uses NO `active` filter (neurons with emission_rao > 0
  routinely have active=False in this view); the design draft's
  absolute "burn_share > 50%" trigger is DROPPED because burn_share is
  ~1.0 structurally for most subnets — only jumps count.
- Cosine similarity on weight vectors is non-discriminative (median
  1.000 even after filtering to rich vectors and excluding top-3
  miners), so D4 uses EXACT-duplicate rich vectors + lagged exact
  duplicates, worded "suspected", warning only, with the measured
  base rate in the evidence. Calibration: exact duplicates are common
  (~16% of rich pairs), so D4 emits INCIDENTS only for pairs with
  MUTUAL bond edges; all other sustained pairs go on the watchlist
  (see detect_d4).
- PHASE 4 (2026-12-25): two D1 mechanism gaps closed, both specified in
  docs/DETECTORS.md during Phase 3 (not fitted to any holdout case):
  `emission_disabled` fires on the subnet_emission_enabled flag 1 -> 0
  (the June 2026 halt mechanism — per-neuron emission never moves for a
  flag halt, so the old halt rule was blind to it); `emission_split_change`
  fires when the owner/validator/miner split (subnet_emission_weights)
  moves >5pp in one tempo (the Axonry cap mechanism — per-miner moves
  were -9.46% each, under the 25% threshold, and owner_share measures the
  owner neuron's emission, not the split). Both fields are None on frozen
  snapshots, so neither fires on the frozen baseline (verified: engine
  counts unchanged after the change).
- PHASE 3 CALIBRATION (2026-12-25): the mutual-bond gate was REMOVED.
  On the full 1.00-week window the exact-duplicate base rate is 23.0%
  (7,582/32,975), 321 pairs sustain >=3 tempos in one week, only 18.7%
  of them have mutual bonds, and flagged pairs do NOT systematically
  earn higher dividends (median flagged-pair dividend / subnet median
  = 0.00; 53/76 below the median) — the gate has no independent support
  and no labeled copying case exists to validate any threshold against.
  Per plan.md §6 / phase2-design.md §4, D4 is DOWNGRADED to a
  watchlist-only detector ("suspected" list, never alerts): detect_d4
  returns ([], watchlist) and the engine reports 0 D4 incidents. The
  list itself is still published (human review, base rate disclosed).
- D6 coldkey flows need materiality floors on the z-rule: |rel| > 0.25
  AND |delta| > 100 TAO, else any move on a flat coldkey history
  scores |z| >> 4 (measured z p50 6.8, max 6885). Without the floors
  D6 fired 681 times in 2 days; with them, 19.
- Level-based signals (D2 miner_share_collapse, D3 mean_consensus_drop,
  D3 stale_validators) are merged into one incident per episode by
  engine.dedup_episodes; without that, D3 alone fired 67 times for a
  handful of persistent states.
- D5 fired 0 incidents in the 2-day window: no sampled subnet was
  bottom-3 by price-proxy EMA and falling >10%, and all sampled
  subnets' immunity expired long ago. Quiet window, not a broken
  detector — 5 of 6 detectors produce alerts on the sampled data.
"""
import math

from baselines import MIN_POINTS, robust_z, rel_change, trailing, ema_series

RAO_PER_TAO = 1_000_000_000


def _incident(detector, sub_signal, feat, severity, title, deviation, reason, evidence):
    return {
        "detector": detector,
        "sub_signal": sub_signal,
        "subnet": feat["netuid"],
        "subnet_name": feat.get("name"),
        "tempo_index": feat["tempo_index"],
        "block": feat["block"],
        "sampled_at": feat["sampled_at"],
        "severity": severity,
        "title": title,
        "deviation": deviation,
        "reason": reason,
        "fp_rate": None,
        "fp_basis": None,
        "evidence": evidence,
    }


# ---------------------------------------------------------------- D1
def detect_d1(feats):
    """Emission jump. Sub-signals: halt (total -> 0 / -50%), owner-share
    jump (>5pp in one tempo, Axonry-style), established-miner emission
    moves (>=3 miners with |d|>25% in one tempo), emission_disabled
    (subnet_emission_enabled 1 -> 0, the June 2026 halt mechanism),
    emission_split_change (owner/validator/miner split moves >5pp in one
    tempo, the Axonry cap mechanism). The last two skip when their field
    is None (frozen snapshots predate the capture)."""
    out = []
    name = feats[0].get("name") if feats else None
    for i, f in enumerate(feats):
        if i == 0:
            continue
        prev = feats[i - 1]
        # (a) halt: total per-block emission collapses
        base = [x["per_block_emission_rao"] for x in feats[:i]]
        med = None
        if len(base) >= MIN_POINTS:
            import statistics
            med = statistics.median(trailing(base))
        if med and med > 0:
            rel = (f["per_block_emission_rao"] - med) / med
            if f["per_block_emission_rao"] == 0 or rel <= -0.5:
                out.append(_incident(
                    "D1", "halt", f, "critical",
                    "Emission halted on SN%d (%s)" % (f["netuid"], name),
                    "per-block emission %.4f TAO vs 7d median %.4f TAO (rel %.2f)" % (
                        f["per_block_emission_rao"] / RAO_PER_TAO,
                        med / RAO_PER_TAO, rel),
                    "Subnet total per-block emission collapsed to zero or "
                    "fell >=50% vs the trailing median. Matches the "
                    "2026-06-22 pattern (57 subnets halted overnight).",
                    {"per_block_emission_tao": f["per_block_emission_rao"] / RAO_PER_TAO,
                     "baseline_median_tao": med / RAO_PER_TAO,
                     "rel_change": round(rel, 4)}))
        # (b) owner share jump
        d_owner = f["owner_share"] - prev["owner_share"]
        if abs(d_owner) > 0.05:
            out.append(_incident(
                "D1", "owner_share_jump", f, "warning",
                "Owner emission share jumped on SN%d (%s)" % (f["netuid"], name),
                "owner share %.3f -> %.3f in one tempo (delta %+.3f)" % (
                    prev["owner_share"], f["owner_share"], d_owner),
                "The subnet owner's slice of per-tempo emission moved by "
                "more than 5 points in one tempo. Matches the Axonry "
                "2026-12-02 pattern (owner hit the 33%% cap, per-UID "
                "emission vector -9.46%%).",
                {"owner_share_prev": round(prev["owner_share"], 4),
                 "owner_share": round(f["owner_share"], 4),
                 "delta_pp": round(d_owner * 100, 2)}))
        # (c) established miners' emission moves
        moved = []
        for uid, em in f["per_uid_emission"].items():
            pe = prev["per_uid_emission"].get(uid, 0)
            if pe > RAO_PER_TAO:  # established earner: >1 TAO/tempo before
                if abs(em - pe) / pe > 0.25:
                    moved.append((uid, pe, em))
        if len(moved) >= 3:
            sev = "critical" if len(moved) >= 10 else "warning"
            out.append(_incident(
                "D1", "miner_emission_moves", f, sev,
                "%d established miners' emission moved >25%% on SN%d (%s)" % (
                    len(moved), f["netuid"], name),
                "%d miners with prior emission >1 TAO/tempo changed by "
                ">25%% in one tempo" % len(moved),
                "A broad move in per-miner emission in a single tempo is "
                "not normal churn (median tempo-to-tempo move is ~0.1%%). "
                "Check for a split/parameter change behind it.",
                {"miners_moved": len(moved),
                 "largest_moves": [
                     {"uid": u, "prev_tao_per_tempo": round(p / RAO_PER_TAO, 4),
                      "now_tao_per_tempo": round(e / RAO_PER_TAO, 4)}
                     for u, p, e in sorted(moved, key=lambda x: -abs(x[2] - x[1]))[:5]]}))
        # (d) emission_disabled: the subnet emission switch flipped 1 -> 0.
        # Fires only on a True -> False transition (a first observation of
        # False with no prior True is not a detected change). Per-neuron
        # emission does not move for a flag halt, so no other D1 rule sees it.
        # The SDK returns the flag as int 1/0 at pinned blocks (and bool at
        # tip), so normalize both forms here; None means "no data".
        def _flag(v):
            if v is True or v == 1 or (isinstance(v, str) and v.lower() in ("true", "1")):
                return True
            if v is False or v == 0 or (isinstance(v, str) and v.lower() in ("false", "0")):
                return False
            return None

        pe = _flag(prev.get("emission_enabled"))
        ce = _flag(f.get("emission_enabled"))
        if pe is True and ce is False:
            out.append(_incident(
                "D1", "emission_disabled", f, "critical",
                "Emission disabled on SN%d (%s)" % (f["netuid"], name),
                "subnet_emission_enabled 1 -> 0 in one tempo",
                "The subnet's emission switch was turned off — the mechanism "
                "behind the 2026-06-22 halt of 57 subnets. Per-neuron "
                "emission and miner share do not move for a flag halt, so "
                "the halt rule, owner-share jump and miner-moves rules are "
                "all blind to it.",
                {"emission_enabled_prev": True, "emission_enabled": False}))
        # (e) emission_split_change: owner/validator/miner split moved >5pp.
        # The 5pp scale matches the owner_share_jump rule; the Axonry move
        # was +7pp owner / -7pp validator. Fires once per tempo, naming the
        # largest move. Skips when either tempo lacks the split.
        ps = prev.get("emission_split")
        cs = f.get("emission_split")
        if ps and cs:
            try:
                deltas = {k: float(cs[k]) - float(ps[k])
                          for k in ("owner", "validator", "miner")}
            except (KeyError, TypeError, ValueError):
                deltas = {}
            if deltas:
                big_k, big_v = max(deltas.items(), key=lambda kv: abs(kv[1]))
                if abs(big_v) > 0.05:
                    out.append(_incident(
                        "D1", "emission_split_change", f, "warning",
                        "Emission split changed on SN%d (%s)" % (f["netuid"], name),
                        "split owner %.2f -> %.2f (%+.1fpp), validator %.2f -> "
                        "%.2f (%+.1fpp), miner %.2f -> %.2f (%+.1fpp)" % (
                            ps["owner"], cs["owner"], deltas["owner"] * 100,
                            ps["validator"], cs["validator"], deltas["validator"] * 100,
                            ps["miner"], cs["miner"], deltas["miner"] * 100),
                        "The subnet owner's emission split moved by more than "
                        "5 points in one tempo — a parameter change, not "
                        "churn. Matches the Axonry 2026-12-02 pattern (owner "
                        "to the 33%% cap, per-UID emission vector -9.46%%).",
                        {"split_prev": {k: round(v, 4) for k, v in ps.items()},
                         "split": {k: round(v, 4) for k, v in cs.items()},
                         "delta_pp": {k: round(v * 100, 2) for k, v in deltas.items()},
                         "largest_move": big_k}))
    return out


# ---------------------------------------------------------------- D2
def detect_d2(feats):
    """Miner-burn jump. Sub-signals: miner-share collapse (jump only,
    baseline-gated), min_burn setting change, persistent high-burn state."""
    out = []
    name = feats[0].get("name") if feats else None
    for i, f in enumerate(feats):
        if i == 0:
            continue
        prev = feats[i - 1]
        # (a) miner-share collapse: relative drop vs trailing median,
        #     only when the baseline miner share is non-trivial.
        hist = [x["miner_share"] for x in feats[:i]]
        if len(hist) >= MIN_POINTS:
            import statistics
            med = statistics.median(trailing(hist))
            if med > 0.01:
                rel = rel_change(f["miner_share"], med)
                if rel is not None and rel <= -0.5:
                    out.append(_incident(
                        "D2", "miner_share_collapse", f, "warning",
                        "Miner payout share collapsed on SN%d (%s)" % (f["netuid"], name),
                        "miner share %.3f vs trailing median %.3f (rel %.2f)" % (
                            f["miner_share"], med, rel),
                        "Miners' slice of emission fell by more than half "
                        "vs baseline. Miner-burn proxy: burn_share "
                        "(1 - miner share) rose to %.3f." % f["burn_share"],
                        {"miner_share": round(f["miner_share"], 4),
                         "baseline_median": round(med, 4),
                         "rel_change": round(rel, 4),
                         "burn_share": round(f["burn_share"], 4)}))
        # single-tempo burn jump (absolute, baseline-gated the same way)
        d_burn = f["burn_share"] - prev["burn_share"]
        if d_burn > 0.20 and prev["miner_share"] > 0.01:
            out.append(_incident(
                "D2", "burn_jump", f, "warning",
                "Miner burn jumped on SN%d (%s)" % (f["netuid"], name),
                "burn_share %.3f -> %.3f in one tempo (+%.2f points)" % (
                    prev["burn_share"], f["burn_share"], d_burn),
                "Burn share (1 - miner emission share) jumped more than "
                "20 points in a single tempo. Matches the Taosis-style "
                "burn events (e.g. SN102 25%% -> 100%%).",
                {"burn_share_prev": round(prev["burn_share"], 4),
                 "burn_share": round(f["burn_share"], 4),
                 "delta_pp": round(d_burn * 100, 2)}))
        # (b) min_burn setting change
        if f["min_burn"] is not None and prev["min_burn"] is not None:
            if abs(f["min_burn"] - prev["min_burn"]) >= 0.1:
                out.append(_incident(
                    "D2", "min_burn_change", f, "warning",
                    "Miner-burn setting changed on SN%d (%s)" % (f["netuid"], name),
                    "min_burn %.3f -> %.3f" % (prev["min_burn"], f["min_burn"]),
                    "The subnet's minimum-burn hyperparameter changed by "
                    ">=0.10 in one tempo. A burn-setting change is the "
                    "config-level cause behind miner-burn events.",
                    {"min_burn_prev": round(prev["min_burn"], 4),
                     "min_burn": round(f["min_burn"], 4)}))
    # (c) persistent high-burn state (one info incident at latest tempo)
    last = feats[-1]
    if last["min_burn"] is not None and last["min_burn"] >= 0.9:
        out.append(_incident(
            "D2", "persistent_high_burn", last, "info",
            "SN%d (%s) is in a persistent high-burn state" % (last["netuid"], name),
            "min_burn %.3f sustained across the sampled window; "
            "miner share %.3f" % (last["min_burn"], last["miner_share"]),
            "Not a jump — a state. The subnet burns (nearly) all miner "
            "emission by setting (cf. Roa SN57, Dec 2026: 100%% miner "
            "burn, 3,518 alpha burned in 27.6h). Miners earn ~nothing here.",
            {"min_burn": round(last["min_burn"], 4),
             "miner_share": round(last["miner_share"], 4),
             "tempos_observed": len(feats)}))
    return out


# ---------------------------------------------------------------- D3
def detect_d3(feats):
    """Consensus / trust anomaly. Uses consensus, incentive and
    last_update — NOT trust/rank (0.0 for every neuron in this SDK
    view). Sub-signals: mean-consensus drop, consensus-participation
    drop, stale validators, consensus->0 flips (Yuma->Null proxy)."""
    out = []
    name = feats[0].get("name") if feats else None
    for i, f in enumerate(feats):
        if i == 0:
            continue
        prev = feats[i - 1]
        hist = [x["mean_consensus"] for x in feats[:i]]
        if len(hist) >= MIN_POINTS:
            import statistics
            med = statistics.median(trailing(hist))
            if med > 0:
                rel = rel_change(f["mean_consensus"], med)
                if rel is not None and rel <= -0.30:
                    out.append(_incident(
                        "D3", "mean_consensus_drop", f, "warning",
                        "Mean validator consensus fell on SN%d (%s)" % (f["netuid"], name),
                        "mean consensus %.4f vs trailing median %.4f (rel %.2f)" % (
                            f["mean_consensus"], med, rel),
                        "Validators' average consensus score dropped by "
                        "more than 30%% vs baseline — validators are "
                        "agreeing less, or fewer validators are in "
                        "consensus at all.",
                        {"mean_consensus": round(f["mean_consensus"], 4),
                         "baseline_median": round(med, 4),
                         "rel_change": round(rel, 4)}))
        # consensus participation drop
        d_pos = f["consensus_positive"] - prev["consensus_positive"]
        if d_pos <= -2:
            out.append(_incident(
                "D3", "consensus_participation_drop", f, "warning",
                "Validators left consensus on SN%d (%s)" % (f["netuid"], name),
                "validators with consensus>0: %d -> %d in one tempo" % (
                    prev["consensus_positive"], f["consensus_positive"]),
                "Two or more validators dropped out of consensus in a "
                "single tempo.",
                {"consensus_positive_prev": prev["consensus_positive"],
                 "consensus_positive": f["consensus_positive"]}))
        # stale validators
        if f["stale_share"] > 0.10:
            sev = "critical" if f["stale_share"] > 0.25 else "warning"
            out.append(_incident(
                "D3", "stale_validators", f, sev,
                "%d%% of validators stale on SN%d (%s)" % (
                    round(f["stale_share"] * 100), f["netuid"], name),
                "%d of %d validators have not updated in >1500 blocks" % (
                    f["stale_validators"], f["validator_count"]),
                "Stale validators (Taostats 'Updated >1500 blocks' "
                "threshold) stop contributing fresh weights; a rising "
                "stale share precedes consensus decay.",
                {"stale_validators": f["stale_validators"],
                 "validator_count": f["validator_count"],
                 "stale_share": round(f["stale_share"], 3)}))
        # consensus -> 0 flips (Yuma -> Null proxy)
        flips = [uid for uid, c in prev["validator_consensus"].items()
                 if c > 0 and f["validator_consensus"].get(uid, 0) == 0]
        if len(flips) >= 3:
            out.append(_incident(
                "D3", "consensus_to_zero", f, "warning",
                "%d validators flipped consensus to zero on SN%d (%s)" % (
                    len(flips), f["netuid"], name),
                "%d validators went from consensus>0 to consensus=0 in "
                "one tempo" % len(flips),
                "A validator whose consensus collapses to zero while the "
                "subnet keeps running is the observable signature of a "
                "Yuma -> Null consensus switch for those validators.",
                {"flipped_uids": sorted(flips)[:10],
                 "flip_count": len(flips)}))
    return out


# ---------------------------------------------------------------- D4
def _vec_key(vec):
    """Hashable exact-identity key for a weight vector."""
    return tuple(sorted(vec.items()))


def detect_d4(feats):
    """Suspected weight-copying — WATCHLIST ONLY (Phase 3 downgrade).

    Cosine similarity is NOT used: measured median 1.000 even for rich
    vectors after excluding top-3 miners, so any cosine threshold is
    meaningless. The detector finds exact-duplicate rich weight vectors
    (>=10 nonzero edges, byte-identical) sustained over consecutive
    tempos, plus lagged exact duplicates B(t) == A(t-1). Wording is
    always 'suspected'. The measured base rate (23.0% of rich pairs are
    exact duplicates in the full window) is reported in every entry so
    the reader can judge it.

    DOWNGRADE (2026-12-25, plan.md §6 fallback): NO pair becomes an
    incident anymore — not even mutual-bond pairs. Evidence: base rate
    23.0% (7,582/32,975 rich pairs per snapshot); 321 pairs sustain
    >=3 tempos in one week (long runs are normal — weights are sticky);
    only 60/321 sustained runs have mutual bonds; flagged pairs do NOT
    earn systematically higher dividends (median flagged-pair dividend
    / subnet-median dividend = 0.00, 53/76 below median), so the
    mutual-bond gate had no independent support; and no labeled
    weight-copying case exists to validate any threshold against. Any
    stricter gate (longer runs, static vectors) would be
    threshold-shopping without labels. Returns ([], watchlist)."""
    incidents = []
    watchlist = []
    name = feats[0].get("name") if feats else None
    # base rate, computed over the whole series (for evidence)
    total_pairs = 0
    dup_pairs = 0
    for f in feats:
        vecs = list(f["rich_weights"].values())
        for i in range(len(vecs)):
            for j in range(i + 1, len(vecs)):
                total_pairs += 1
                if _vec_key(vecs[i]) == _vec_key(vecs[j]):
                    dup_pairs += 1
    base_rate = (dup_pairs / total_pairs) if total_pairs else 0.0

    # Track exact-duplicate pair runs across consecutive sampled tempos.
    # Runs are keyed by PAIR only: the shared vector itself changes when
    # validators update, but the pair staying identical is the signal.
    # (Keying runs by (pair, vector) was a bug: it broke every run at
    # length 1-2 whenever the shared vector changed.)
    runs = {}  # (uid_a, uid_b) -> {"start": idx, "last": idx}
    closed = []

    def close_runs(upto_idx):
        for pair, run in list(runs.items()):
            if run["last"] < upto_idx:
                closed.append((pair, run))
                del runs[pair]

    for idx, f in enumerate(feats):
        keys = {}
        for uid, vec in f["rich_weights"].items():
            keys.setdefault(_vec_key(vec), []).append(uid)
        present = set()
        for key, uids in keys.items():
            if len(uids) < 2:
                continue
            for i in range(len(uids)):
                for j in range(i + 1, len(uids)):
                    pair = (min(uids[i], uids[j]), max(uids[i], uids[j]))
                    present.add(pair)
                    if pair in runs:
                        runs[pair]["last"] = idx
                    else:
                        runs[pair] = {"start": idx, "last": idx}
        # close runs whose pair is absent this tempo
        for pair in list(runs):
            if pair not in present:
                closed.append((pair, runs.pop(pair)))
    close_runs(len(feats))

    for (ua, ub), run in closed:
        length = run["last"] - run["start"] + 1
        if length < 3:
            continue
        f = feats[run["last"]]
        # bonds cross-check: mutual bond edges?
        bonds = f["bonds"] or {}
        mutual = False
        try:
            ba = bonds.get(str(ua)) or bonds.get(ua) or {}
            bb = bonds.get(str(ub)) or bonds.get(ub) or {}
            mutual = (str(ub) in ba or ub in ba) and (str(ua) in bb or ua in bb)
        except Exception:
            mutual = False
        entry = _incident(
            "D4", "exact_duplicate_weights", f, "warning",
            "Suspected weight-copying: validators %d and %d on SN%d (%s)" % (
                ua, ub, f["netuid"], name),
            "identical rich weight vectors (>=10 nonzero edges) for %d "
            "consecutive tempos" % length,
            "Two validators with >=10 nonzero weight edges set "
            "byte-identical weights for %d tempos in a row. This is "
            "SUSPECTED copying, not proof: %.1f%% of rich validator "
            "pairs share identical vectors in this window, so the "
            "signal is the persistence plus the bonds cross-check, "
            "not the similarity alone." % (length, base_rate * 100),
            {"validator_a": ua, "validator_b": ub,
             "consecutive_tempos": length,
             "tempo_range": [feats[run["start"]]["tempo_index"], f["tempo_index"]],
             "bonds_mutual": mutual,
             "confidence": "medium" if mutual else "low",
             "base_rate_exact_duplicate_pairs": round(base_rate, 4)})
        watchlist.append(entry)  # Phase 3 downgrade: D4 never alerts; all sustained pairs are watchlist

    # Lagged exact duplicates: B(t) == A(t-1), different validators.
    # A genuine copy event requires BOTH sides to have moved: the copier
    # must have CHANGED its vector this tempo (to the source's old one)
    # and the source must have moved on. Without this, staggered updates
    # between two honest validators sharing a formula fire constantly.
    lag_runs = {}
    lag_closed = []
    for idx in range(1, len(feats)):
        cur = feats[idx]["rich_weights"]
        prv = feats[idx - 1]["rich_weights"]
        prev_keys = {}
        for uid, vec in prv.items():
            prev_keys.setdefault(_vec_key(vec), []).append(uid)
        present = set()
        for uid, vec in cur.items():
            if _vec_key(vec) == _vec_key(prv.get(uid, {})):
                continue  # copier did not change this tempo: no copy event
            for auid in prev_keys.get(_vec_key(vec), []):
                if auid == uid:
                    continue
                if _vec_key(prv.get(auid, {})) == _vec_key(cur.get(auid, {})):
                    continue  # source did not move on: no copy event
                pair = (auid, uid)  # (source tempo t-1, copier tempo t)
                present.add(pair)
                if pair in lag_runs:
                    lag_runs[pair]["last"] = idx
                else:
                    lag_runs[pair] = {"start": idx, "last": idx}
        for pair in list(lag_runs):
            if pair not in present:
                lag_closed.append((pair, lag_runs.pop(pair)))
    for pair in list(lag_runs):
        lag_closed.append((pair, lag_runs.pop(pair)))
    for (src, copier), run in lag_closed:
        length = run["last"] - run["start"] + 1
        if length < 2:
            continue
        f = feats[run["last"]]
        bonds = f["bonds"] or {}
        mutual = False
        try:
            bs = bonds.get(str(src)) or bonds.get(src) or {}
            bc = bonds.get(str(copier)) or bonds.get(copier) or {}
            mutual = (str(copier) in bs or copier in bs) and (str(src) in bc or src in bc)
        except Exception:
            mutual = False
        entry = _incident(
            "D4", "lagged_exact_duplicate", f, "warning",
            "Suspected weight-copying (lagged): validator %d copies %d "
            "on SN%d (%s)" % (copier, src, f["netuid"], name),
            "validator %d's weights at tempo t equal validator %d's "
            "weights at tempo t-1 for %d consecutive tempos" % (
                copier, src, length),
            "A one-tempo-lagged exact copy is the signature that "
            "defeats commit-reveal (copy yesterday's revealed weights "
            "today). SUSPECTED, not proof — see D4 base rate.",
            {"source_validator": src, "copier_validator": copier,
             "consecutive_tempos": length,
             "tempo_range": [feats[run["start"]]["tempo_index"], f["tempo_index"]],
             "bonds_mutual": mutual,
             "confidence": "medium" if mutual else "low",
             "base_rate_exact_duplicate_pairs": round(base_rate, 4)})
        watchlist.append(entry)  # Phase 3 downgrade: D4 never alerts; all sustained pairs are watchlist
    return incidents, watchlist


# ---------------------------------------------------------------- D5
def detect_d5(feats, all_series, probe_counts):
    """Deregistration risk. Price proxy = subnet-aggregate
    tao_stake/alpha_stake (median-of-neurons is 0 for most subnets).
    Risk = price-EMA rank (lowest = closest to the deregistration
    line) + new-registration pressure + immunity countdown."""
    out = []
    name = feats[0].get("name") if feats else None
    # EMA of the price proxy for every subnet, ranked at the latest tempo.
    emas = {}
    for netuid, series in all_series.items():
        vals = [f["price_proxy"] for f in series if f["price_proxy"]]
        if len(vals) >= MIN_POINTS:
            emas[netuid] = ema_series(vals, span=10)[-1]
    if feats[0]["netuid"] not in emas:
        return out  # not enough history for a price EMA
    ranked = sorted(emas.items(), key=lambda kv: kv[1])
    rank = {n: i + 1 for i, (n, _) in enumerate(ranked)}
    n_ranked = len(ranked)
    my_rank = rank[feats[0]["netuid"]]
    # price EMA movement vs the early window
    vals = [f["price_proxy"] for f in feats if f["price_proxy"]]
    early = vals[:5]
    import statistics
    early_med = statistics.median(early) if early else None
    last_ema = emas[feats[0]["netuid"]]
    rel = rel_change(last_ema, early_med) if early_med else None
    new_reg = False
    if len(probe_counts) >= 2 and probe_counts[-1] > probe_counts[0]:
        new_reg = True
    last = feats[-1]
    if my_rank <= 3 and rel is not None and rel <= -0.10:
        sev = "critical" if new_reg else "warning"
        out.append(_incident(
            "D5", "price_ema_bottom_rank", last, sev,
            "SN%d (%s) is near the deregistration line" % (last["netuid"], name),
            "price-proxy EMA rank %d/%d (lowest = closest to "
            "deregistration); EMA down %.1f%% vs the early window" % (
                my_rank, n_ranked, rel * 100),
            "Deregistration removes the lowest-EMA-price non-immune "
            "subnet when a new subnet registers. This subnet is in "
            "the bottom 3 by price-proxy EMA and its price has fallen "
            ">10%%.%s" % (" A new subnet registered in this window, "
                          "raising the pressure." if new_reg else ""),
            {"price_ema_rank": my_rank, "ranked_subnets": n_ranked,
             "price_ema": round(last_ema, 4),
             "ema_rel_change": round(rel, 4),
             "new_registration_in_window": new_reg,
             "immunity_remaining_blocks": last["immunity_remaining"]}))
    elif rel is not None and rel <= -0.20:
        out.append(_incident(
            "D5", "price_ema_fall", last, "warning",
            "Price proxy fell >20%% on SN%d (%s)" % (last["netuid"], name),
            "price-proxy EMA down %.1f%% vs the early window (rank "
            "%d/%d)" % (rel * 100, my_rank, n_ranked),
            "A >20%% fall in the subnet's aggregate tao/alpha price "
            "proxy, regardless of rank — the deregistration line is "
            "moving toward this subnet.",
            {"price_ema_rank": my_rank, "ranked_subnets": n_ranked,
             "price_ema": round(last_ema, 4),
             "ema_rel_change": round(rel, 4),
             "new_registration_in_window": new_reg,
             "immunity_remaining_blocks": last["immunity_remaining"]}))
    # immunity countdown (only fires when immunity is still live)
    if (last["immunity_remaining"] is not None and 0 < last["immunity_remaining"] < 50400
            and my_rank <= 5):
        out.append(_incident(
            "D5", "immunity_countdown", last, "warning",
            "SN%d (%s) immunity expires soon and price rank is low" % (
                last["netuid"], name),
            "immunity remaining %d blocks (~%.1f days); price-EMA rank "
            "%d/%d" % (last["immunity_remaining"],
                       last["immunity_remaining"] * 12 / 86400,
                       my_rank, n_ranked),
            "Once immunity expires, a bottom-ranked subnet is the "
            "first deregistration candidate when a new subnet registers.",
            {"price_ema_rank": my_rank, "ranked_subnets": n_ranked,
             "immunity_remaining_blocks": last["immunity_remaining"]}))
    return out


# ---------------------------------------------------------------- D6
def detect_d6(feats):
    """Large-flow anomaly. Per-coldkey total-stake tempo deltas, with
    floors (prev stake > 10 TAO, |delta| > 1 TAO) so dust and new
    registrations do not dominate. Triggers: robust z-score |z| > 4 vs
    the coldkey's own trailing deltas, or |delta| > 5% of the subnet's
    total stake at that tempo."""
    out = []
    name = feats[0].get("name") if feats else None
    # Build per-coldkey series of (tempo_idx, stake_rao).
    per_ck = {}
    for i, f in enumerate(feats):
        for ck, stake in f["coldkey_stake"].items():
            per_ck.setdefault(ck, []).append((i, stake))
    for ck, series in per_ck.items():
        if len(series) < 2:
            continue
        # relative deltas between consecutive sampled tempos
        deltas = []  # (feat_idx, rel_delta, abs_delta_rao, prev_stake)
        for k in range(1, len(series)):
            i_prev, prev_stake = series[k - 1]
            i_cur, cur_stake = series[k]
            if feats[i_cur]["tempo_index"] != feats[i_prev]["tempo_index"] + 1 and \
               feats[i_cur]["tempo_index"] - feats[i_prev]["tempo_index"] > 2:
                continue  # gap in sampling; skip the delta
            if prev_stake > 10 * RAO_PER_TAO and abs(cur_stake - prev_stake) > RAO_PER_TAO:
                deltas.append((i_cur, (cur_stake - prev_stake) / prev_stake,
                               cur_stake - prev_stake, prev_stake))
        for pos, (i_cur, rel, abs_d, prev_stake) in enumerate(deltas):
            f = feats[i_cur]
            hist = [d[1] for d in deltas[:pos]]
            z = robust_z(rel, trailing(hist)) if len(hist) >= MIN_POINTS else None
            abs_rule = abs(abs_d) > 0.05 * f["total_stake_rao"]
            # Materiality floors on the z-rule: without them, any move
            # on a flat coldkey history scores |z| >> 4 (measured z
            # p50 6.8, max 6885 on raw relative deltas). A flow only
            # counts if it is BOTH statistically odd AND material:
            # >25% relative AND >100 TAO absolute.
            material = abs(rel) > 0.25 and abs(abs_d) > 100 * RAO_PER_TAO
            if ((z is not None and abs(z) > 4 and material) or abs_rule):
                sev = "critical" if abs_rule else "warning"
                out.append(_incident(
                    "D6", "coldkey_flow", f, sev,
                    "Large stake flow for a coldkey on SN%d (%s)" % (f["netuid"], name),
                    "coldkey %s... stake %.1f -> %.1f TAO in one tempo "
                    "(rel %+.2f%s)" % (ck[:12], prev_stake / RAO_PER_TAO,
                                      (prev_stake + abs_d) / RAO_PER_TAO, rel,
                                      "; robust z=%.1f" % z if z is not None else ""),
                    "A single coldkey moved a large amount of stake in "
                    "one tempo — the tempo-scale signature of the "
                    "2024-07-02 $8M drain pattern. Tempo sampling "
                    "cannot catch minute-scale moves; this is the "
                    "tempo-scale version of that signal.",
                    {"coldkey": ck,
                     "prev_stake_tao": round(prev_stake / RAO_PER_TAO, 2),
                     "delta_tao": round(abs_d / RAO_PER_TAO, 2),
                     "rel_change": round(rel, 4),
                     "robust_z": round(z, 2) if z is not None else None,
                     "abs_rule_5pct_subnet_stake": bool(abs_rule)}))
    return out


DETECTORS = {
    "D1": detect_d1,
    "D2": detect_d2,
    "D3": detect_d3,
    "D4": detect_d4,
    "D6": detect_d6,
}
