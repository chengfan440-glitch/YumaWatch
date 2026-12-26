#!/usr/bin/env python3
"""YumaWatch detection engine: read the Phase 1 sampler SQLite DB
(read-only), run detectors D1-D6, write incidents.json + seed aggregates
for the static frontend.

Usage (from yuma-watch/):
    python3 detectors/engine.py [--db ../data/snapshots.sqlite3]
                                [--out frontend/data]
                                [--no-seed]

No network, no wallet, no chain writes. Deterministic for a fixed DB:
re-running on the same DB reproduces the same incidents.json.
"""
import argparse
import json
import os
import statistics
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from baselines import MIN_POINTS  # noqa: E402
from detectors import DETECTORS, detect_d5  # noqa: E402
from features import load_snapshots, build_series  # noqa: E402

BLOCK_SECONDS = 12
WEEK_SECONDS = 7 * 24 * 3600


def dedup_episodes(incidents):
    """Merge level-based signals into one incident per episode.

    Jump-based signals (single-tempo deltas) are already episodic and
    pass through untouched. Level-based signals (a condition that stays
    true while a metric is depressed) would otherwise emit one incident
    per tempo for the whole episode — e.g. D3 stale_validators fired
    51 times for a handful of persistent states. Only the first
    incident of each maximal run of consecutive tempos is kept, and it
    is annotated with the episode length and last tempo.
    """
    LEVEL_SIGNALS = {
        ("D2", "miner_share_collapse"),
        ("D3", "mean_consensus_drop"),
        ("D3", "stale_validators"),
    }
    out = []
    groups = {}
    for inc in incidents:
        key = (inc["detector"], inc["sub_signal"], inc["subnet"])
        if (inc["detector"], inc["sub_signal"]) in LEVEL_SIGNALS:
            groups.setdefault(key, []).append(inc)
        else:
            out.append(inc)
    for key, lst in groups.items():
        lst.sort(key=lambda i: i["tempo_index"])
        episode = [lst[0]]
        for inc in lst[1:]:
            if inc["tempo_index"] == episode[-1]["tempo_index"] + 1:
                episode.append(inc)
            else:
                out.append(_merge_episode(episode))
                episode = [inc]
        out.append(_merge_episode(episode))
    return out


def _merge_episode(episode):
    first = episode[0]
    if len(episode) == 1:
        return first
    first = dict(first)
    first["evidence"] = dict(first["evidence"])
    first["evidence"]["episode_tempos"] = len(episode)
    first["evidence"]["episode_last_tempo"] = episode[-1]["tempo_index"]
    first["evidence"]["episode_last_sampled_at"] = episode[-1]["sampled_at"]
    first["deviation"] = first["deviation"] + (
        " (condition held for %d consecutive tempos, through tempo %d)"
        % (len(episode), episode[-1]["tempo_index"]))
    return first


def load_fp_calibration(out_dir):
    """Embed the Phase 3 labeled-window FP calibration from backtest.json
    (same output dir) when it exists; otherwise the observed-only fallback.
    Single source of truth is backtest.json (written by backtest.py)."""
    path = os.path.join(out_dir, "backtest.json")
    try:
        with open(path) as fh:
            doc = json.load(fh)
        cal = doc.get("fp_calibration")
        if isinstance(cal, dict):
            return cal
    except Exception:
        pass
    return {
        "method": "observed rates only — backtest.json not present; "
                  "run detectors/backtest.py first for the labeled-window calibration",
        "labeled_window_alerts": None,
        "true_positives": None,
        "false_positives": None,
    }


def compute_fp_rates(incidents, n_baseline_subnets, window_weeks):
    """Observed alert rate per subnet-week, per detector, PLUS the
    Phase 3 labeled-window calibration (see backtest.json).

    The per-incident `fp_rate` number is still the observed rate on the
    sampled window. It is NOT a false-positive probability. What Phase 3
    adds (2026-12-25 archive backtest, 5 labeled cases, 18 alerts in
    labeled case windows: 16 true positives, 2 false positives, both
    root-caused) is the `fp_basis` text below and the top-level
    `fp_calibration` block in incidents.json: per-detector FP shares
    measured on labeled windows, with n stated. D1: 2/14 FP (14%);
    D2: 0/4 FP (n=4 — wide uncertainty); D3/D5/D6: no alerts in any
    labeled case window, so no calibrated FP exists for them (reported
    as "not covered", never as 0%). D4 has no incidents anymore
    (watchlist-only since the Phase 3 downgrade) and no incident rate.
    """
    counts = {}
    for inc in incidents:
        counts[inc["detector"]] = counts.get(inc["detector"], 0) + 1
    rates = {}
    for det, c in counts.items():
        denom = n_baseline_subnets * window_weeks
        rates[det] = (c / denom) if denom else None
    basis = (
        "observed alerts per subnet-week on the sampled window "
        "(%d subnets with >=%d tempo points, %.2f weeks). NOT a "
        "calibrated false-positive probability. Labeled-window "
        "calibration (Phase 3, 2026-12-25 archive backtest): 18 alerts "
        "in labeled case windows, 16 true positives, 2 false positives "
        "(both root-caused — see backtest.json fp_calibration): D1 FP "
        "share 2/14 (14%%), D2 0/4 (n=4, wide uncertainty); D3/D5/D6 "
        "had no alerts in labeled windows (not covered, not 0%%); D4 "
        "is watchlist-only and has no incident rate." % (
            n_baseline_subnets, MIN_POINTS, window_weeks)
    )
    for inc in incidents:
        inc["fp_rate"] = rates.get(inc["detector"])
        inc["fp_basis"] = basis
    return rates


def export_seed(series, incidents_by_subnet, out_dir):
    """Per-subnet aggregate series for the frontend (small JSON, safe
    to commit — the ~90MB SQLite DB is never committed)."""
    seed_dir = os.path.join(out_dir, "seed")
    os.makedirs(seed_dir, exist_ok=True)
    index = []
    for netuid in sorted(series):
        feats = series[netuid]
        last = feats[-1]
        # latest rich weights, clipped to top-20 validators x top-20
        # miners by weight (heatmap performance: never render full 256).
        w = last["rich_weights"]
        val_totals = sorted(
            ((uid, sum(v.values())) for uid, v in w.items()),
            key=lambda kv: -kv[1])[:20]
        top_vals = [u for u, _ in val_totals]
        miners = set()
        for u in top_vals:
            miners.update(sorted(w[u], key=lambda m: -w[u][m])[:20])
        top_miners = sorted(miners)[:20]
        weights_clip = {
            str(u): {str(m): w[u][m] for m in top_miners if m in w[u]}
            for u in top_vals
        }
        doc = {
            "netuid": netuid,
            "name": last.get("name"),
            "tempos": [
                {
                    "tempo_index": f["tempo_index"],
                    "block": f["block"],
                    "sampled_at": f["sampled_at"],
                    "per_block_emission_tao": round(f["per_block_emission_tao"], 6),
                    "miner_share": round(f["miner_share"], 4),
                    "burn_share": round(f["burn_share"], 4),
                    "owner_share": round(f["owner_share"], 4),
                    "mean_consensus": round(f["mean_consensus"], 4),
                    "consensus_positive": f["consensus_positive"],
                    "validator_count": f["validator_count"],
                    "stale_validators": f["stale_validators"],
                    "price_proxy": (round(f["price_proxy"], 4)
                                    if f["price_proxy"] is not None else None),
                    "min_burn": f["min_burn"],
                }
                for f in feats
            ],
            "latest_weights": weights_clip,
            "latest_weights_validators": top_vals,
            "latest_weights_miners": top_miners,
            "incident_ids": [i["id"] for i in incidents_by_subnet.get(netuid, [])],
        }
        with open(os.path.join(seed_dir, "%d.json" % netuid), "w") as fh:
            json.dump(doc, fh)
        index.append({"netuid": netuid, "name": last.get("name"),
                      "tempos": len(feats),
                      "incidents": len(doc["incident_ids"])})
    with open(os.path.join(seed_dir, "index.json"), "w") as fh:
        json.dump({"subnets": index}, fh)
    return index


def main():
    ap = argparse.ArgumentParser(description="YumaWatch detection engine")
    ap.add_argument("--db", default="../../data/snapshots.sqlite3",
                    help="sampler SQLite DB (read-only)")
    ap.add_argument("--out", default="../frontend/data",
                    help="output dir for incidents.json + seed/")
    ap.add_argument("--no-seed", action="store_true",
                    help="skip seed export")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.normpath(os.path.join(here, args.db))
    out_dir = os.path.normpath(os.path.join(here, args.out))
    os.makedirs(out_dir, exist_ok=True)

    by_net, probes, n_rows = load_snapshots(db_path)
    series = build_series(by_net)
    probe_counts = [p[2] for p in probes]

    n_baseline = sum(1 for s in series.values() if len(s) >= MIN_POINTS)
    blocks = [f["block"] for s in series.values() for f in s]
    window_weeks = max((max(blocks) - min(blocks)) * BLOCK_SECONDS, 1) / WEEK_SECONDS

    incidents = []
    watchlist = []
    warming_up = []
    for netuid in sorted(series):
        feats = series[netuid]
        if len(feats) < MIN_POINTS:
            warming_up.append(netuid)
            continue
        for det in ("D1", "D2", "D3", "D6"):
            incidents.extend(DETECTORS[det](feats))
        d4_incidents, d4_watchlist = DETECTORS["D4"](feats)
        incidents.extend(d4_incidents)
        watchlist.extend(d4_watchlist)
        incidents.extend(detect_d5(feats, series, probe_counts))

    # stable ids, newest first
    incidents = dedup_episodes(incidents)
    incidents.sort(key=lambda i: (i["sampled_at"], i["detector"], i["sub_signal"]),
                   reverse=True)
    for k, inc in enumerate(incidents, 1):
        inc["id"] = "YW-%04d" % k
    watchlist.sort(key=lambda i: (i["sampled_at"], i["detector"], i["sub_signal"]),
                   reverse=True)
    for k, inc in enumerate(watchlist, 1):
        inc["id"] = "YW-WL-%04d" % k
    rates = compute_fp_rates(incidents, n_baseline, window_weeks)

    by_subnet = {}
    for inc in incidents:
        by_subnet.setdefault(inc["subnet"], []).append(inc)
    if not args.no_seed:
        export_seed(series, by_subnet, out_dir)

    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "db_rows": n_rows,
        "subnets": len(series),
        "subnets_with_baseline": n_baseline,
        "warming_up_subnets": warming_up,
        "window_weeks": round(window_weeks, 3),
        "fp_rates_per_subnet_week": {k: (round(v, 3) if v is not None else None)
                                     for k, v in rates.items()},
        "fp_calibration": load_fp_calibration(out_dir),
        "incidents": incidents,
        "watchlist": watchlist,
        "watchlist_note": (
            "D4 suspected weight-copying pairs (Phase 3 downgrade, "
            "2026-12-25: D4 is watchlist-only and never alerts — see "
            "docs/DETECTORS.md). Exact-duplicate rich weight vectors "
            "are common (~23.0% of rich-validator pairs on this "
            "1.00-week frozen window, 7,582 of 32,975 per-snapshot "
            "pairs), so these are listed for human review only, with "
            "the base rate disclosed on each entry. The mutual-bond "
            "gate was removed: flagged pairs do not systematically "
            "earn higher dividends and no labeled copying case exists "
            "to validate any threshold against."),
    }
    with open(os.path.join(out_dir, "incidents.json"), "w") as fh:
        json.dump(doc, fh, indent=1)

    counts = {}
    for inc in incidents:
        counts[inc["detector"]] = counts.get(inc["detector"], 0) + 1
    print("YumaWatch engine: %d snapshots, %d subnets (%d with baseline, "
          "%d warming up), %.2f weeks" % (
              n_rows, len(series), n_baseline, len(warming_up), window_weeks))
    for det in ("D1", "D2", "D3", "D4", "D5", "D6"):
        print("  %s: %d incidents (%.3f per subnet-week)" % (
            det, counts.get(det, 0), rates.get(det, 0) or 0))
    print("  total: %d incidents, %d watchlist entries -> %s" % (
        len(incidents), len(watchlist), os.path.join(out_dir, "incidents.json")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
