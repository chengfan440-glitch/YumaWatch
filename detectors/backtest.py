#!/usr/bin/env python3
"""YumaWatch backtest scaffold (Phase 2).

Declares the ground-truth case set, the tuning/holdout split (lesson
55: tuning cases must not double as scoring cases), and produces
backtest.json from the engine's incidents.json:

- FP table: observed alerts per subnet-week by detector on the sampled
  window (real, measured).
- State checks: case CONDITIONS that are verifiable in the sampled
  window even though the case EVENTS predate sampling (e.g. Roa SN57
  is still in 100% burn in-window).
- Case detection: PENDING. All five case events predate the sampled
  window (sampling started 2026-12-07; the newest case is 2026-12-02).
  Scoring them needs archive data for the case windows — that is
  Phase 3 (Dec 25-Jan 2). This file must NOT claim detections it
  cannot run.

Usage (from yuma-watch/):
    python3 detectors/backtest.py [--incidents frontend/data/incidents.json]
                                  [--out frontend/data/backtest.json]
"""
import argparse
import json
import os
import sys

# Ground-truth cases (research-competitors.md §2; dates + sources there).
CASES = [
    {
        "id": "A-20240702-theft",
        "title": "$8M wallet drain (PyPI malicious package)",
        "date": "2024-07-02",
        "detector": "D6",
        "expected_signal": "large transfer/stake flow within minutes of 19:06 UTC",
        "source": "theblock.co / coindesk.com / halborn.com",
        "split": "holdout",
    },
    {
        "id": "B-20260622-halt",
        "title": "57 subnets' emissions halted overnight (OTF cleanup)",
        "date": "2026-06-22",
        "detector": "D1",
        "expected_signal": "emission to zero + no active miner allocation",
        "source": "ourcryptotalk.com / hackernoon.com / ainvest.com",
        "split": "tuning",
    },
    {
        "id": "C-20261202-roa-burn",
        "title": "Roa SN57 100% miner burn (3,518 alpha in 27.6h)",
        "date": "2026-12-02",
        "detector": "D2",
        "expected_signal": "miner burn 0 -> 100%, miners earn ~nothing",
        "source": "tao-observer.com/roa-burn",
        "split": "tuning",
    },
    {
        "id": "D-20261202-axonry-cap",
        "title": "Axonry hits 33% owner cap, per-UID emission vector -9.46%",
        "date": "2026-12-02",
        "detector": "D1",
        "expected_signal": "owner share jump, per-UID emission -9.46%",
        "source": "tao-observer.com/library (2026-12-06 entry)",
        "split": "holdout",
    },
    {
        "id": "E-20261130-multiburn",
        "title": "Multi-subnet miner-burn jumps (SN102 25%->100%, SN71, SN81, SN70, SN2, SN49)",
        "date": "2026-11-30 to 2026-12-05",
        "detector": "D2",
        "expected_signal": "burn jumps 25-100% across several subnets",
        "source": "taosis.com news series",
        "split": "tuning",
    },
]


def main():
    ap = argparse.ArgumentParser(description="YumaWatch backtest scaffold")
    ap.add_argument("--incidents", default="../frontend/data/incidents.json")
    ap.add_argument("--out", default="../frontend/data/backtest.json")
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    inc_path = os.path.normpath(os.path.join(here, args.incidents))
    out_path = os.path.normpath(os.path.join(here, args.out))

    incidents = []
    meta = {}
    if os.path.exists(inc_path):
        with open(inc_path) as fh:
            doc = json.load(fh)
        incidents = doc.get("incidents", [])
        meta = {k: doc.get(k) for k in (
            "generated_at", "db_rows", "subnets", "subnets_with_baseline",
            "window_weeks", "fp_rates_per_subnet_week")}

    # FP table from the engine run (measured, not claimed).
    fp_table = {}
    for inc in incidents:
        d = fp_table.setdefault(inc["detector"], {"incidents": 0, "subnets": set()})
        d["incidents"] += 1
        d["subnets"].add(inc["subnet"])
    for d in fp_table.values():
        d["subnets"] = sorted(d["subnets"])

    # State checks verifiable in the sampled window.
    state_checks = []
    d2_info = [i for i in incidents
               if i["detector"] == "D2" and i["sub_signal"] == "persistent_high_burn"]
    for inc in d2_info:
        state_checks.append({
            "case_id": "C-20261202-roa-burn",
            "check": "SN%d still in >=90%% miner burn in the sampled window" % inc["subnet"],
            "result": "confirmed in-window",
            "detail": "min_burn %.3f, miner share %.3f across %d tempos" % (
                inc["evidence"]["min_burn"], inc["evidence"]["miner_share"],
                inc["evidence"]["tempos_observed"]),
        })
    if not state_checks:
        state_checks.append({
            "case_id": "C-20261202-roa-burn",
            "check": "SN57 still in >=90% miner burn in the sampled window",
            "result": "not observed in this run",
            "detail": "No persistent-high-burn incident was emitted; "
                      "check the engine output.",
        })

    doc = {
        "status": "scaffold — case detection pending Phase 3 (archive data)",
        "note": "All five case events predate the sampled window "
                "(sampling started 2026-12-07; newest case 2026-12-02). "
                "Detection/lead-time scoring needs archive data for the "
                "case windows and runs in Phase 3 (Dec 25-Jan 2). "
                "Thresholds must be tuned ONLY on the tuning split "
                "(B, C, E) and scored on the holdout split (A, D).",
        "cases": [
            dict(c, detected=None, lead_time_tempos=None, lead_time_minutes=None)
            for c in CASES
        ],
        "holdout_split": {
            "tuning": ["B-20260622-halt", "C-20261202-roa-burn", "E-20261130-multiburn"],
            "holdout": ["A-20240702-theft", "D-20261202-axonry-cap"],
        },
        "fp_table_observed": fp_table,
        "fp_rates_per_subnet_week": meta.get("fp_rates_per_subnet_week"),
        "window_weeks": meta.get("window_weeks"),
        "state_checks": state_checks,
        "engine_meta": meta,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump(doc, fh, indent=1)
    print("YumaWatch backtest scaffold: %d cases, %d state checks, "
          "%d detectors in FP table -> %s" % (
              len(CASES), len(state_checks), len(fp_table), out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
