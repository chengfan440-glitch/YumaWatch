"""YumaWatch feature extraction: one feature dict per (netuid, tempo).

Reads sampler snapshot payloads (schema: sampler/README.md) and derives
the per-tempo quantities the six detectors need. Pure stdlib.

Measured data facts this module encodes (verified 2026-12-09 on the
sampled DB, 674 snapshots / 36 subnets):
- `trust` and `rank` are 0.0 for every neuron in this SDK fetch view,
  so no detector may use them. D3 uses `consensus`, `incentive`,
  `dividends` and `last_update` instead.
- `weights` is sparse; many validators set a single edge. A weight
  vector only counts as "rich" with >= RICH_MIN_EDGES nonzero edges.
- `miner_share` is computed WITHOUT an `active` filter: neurons with
  emission_rao > 0 routinely have active=False in this view (their
  last_update can be ~200k blocks old), so filtering on `active`
  zeroes the signal. Documented deviation from the design draft.
- `min_burn` is a hyperparameter in units of 1e-9 (990_000_000 ~= 0.99).
- `emission_enabled` / `emission_weights` (Phase 4, 2026-12-25): the
  subnet emission on/off flag and the owner/validator/miner split, read
  from the payload when the sampler / archive fetcher captured them.
  Frozen snapshots predate the capture, so both are None there and the
  D1 sub-signals that read them simply do not fire — the frozen baseline
  is untouched by construction.
- The owner neuron (coldkey/hotkey match) exists in every sampled
  subnet; its emission share ranges 0.000-0.900.
- Per-block emission of a subnet total is flat over the sampled
  window (max tempo-to-tempo rel. change 0.0000), so D1 tracks
  per-neuron emission moves and the owner share instead of the total.
"""
import json
import math
import sqlite3

RAO_PER_TAO = 1_000_000_000
RICH_MIN_EDGES = 10        # a weight vector needs this many nonzero edges
RICH_MIN_COMMON = 10       # common nonzero miners needed for a pair test
STALE_BLOCKS = 1500        # Taostats "Updated >1500 blocks" alert threshold


def load_snapshots(db_path):
    """Load all snapshots from the sampler DB, read-only.

    Returns a dict: netuid -> list of (tempo_index, block, sampled_at,
    payload_dict), sorted by tempo_index. Also returns the probes list
    (ts, block, subnet_count) and the raw row count.
    """
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    rows = conn.execute(
        "SELECT netuid, tempo_index, block, sampled_at, payload "
        "FROM snapshots ORDER BY netuid, tempo_index"
    ).fetchall()
    probes = conn.execute(
        "SELECT ts, block, subnet_count FROM probes ORDER BY ts"
    ).fetchall()
    conn.close()
    by_net = {}
    for netuid, tempo_index, block, sampled_at, payload in rows:
        by_net.setdefault(netuid, []).append(
            (tempo_index, block, sampled_at, json.loads(payload))
        )
    return by_net, probes, len(rows)


def _rich_weights(weights):
    """Return {validator_uid: {miner_uid: w}} keeping only validators
    with >= RICH_MIN_EDGES nonzero edges (degenerate single-edge
    vectors carry no copying signal). Keys/values as ints/floats."""
    out = {}
    for v, edges in (weights or {}).items():
        nz = {int(m): float(x) for m, x in edges.items() if float(x) > 0}
        if len(nz) >= RICH_MIN_EDGES:
            out[int(v)] = nz
    return out


def extract_features(netuid, tempo_index, block, sampled_at, payload):
    """Derive one feature dict from a single snapshot payload."""
    neurons = payload.get("neurons") or []
    tempo = payload.get("tempo") or 360
    hparams = payload.get("hyperparameters") or {}
    owner_cold = payload.get("owner_coldkey")
    owner_hot = payload.get("owner_hotkey")

    total_em = 0
    miner_em = 0
    owner_em = 0
    validator_count = 0
    consensus_sum = 0.0
    consensus_pos = 0
    stale_validators = 0
    incentive_pos = 0
    total_stake = 0
    tao_stake = 0
    alpha_stake = 0
    birth_block = None
    per_uid_emission = {}
    coldkey_stake = {}
    validator_consensus = {}

    for neu in neurons:
        em = neu.get("emission_rao") or 0
        total_em += em
        total_stake += neu.get("total_stake_rao") or 0
        tao_stake += neu.get("tao_stake_rao") or 0
        alpha_stake += neu.get("alpha_stake_rao") or 0
        per_uid_emission[neu.get("uid")] = em
        ck = neu.get("coldkey")
        if ck:
            coldkey_stake[ck] = coldkey_stake.get(ck, 0) + (neu.get("total_stake_rao") or 0)
        bar = neu.get("block_at_registration")
        if bar:
            birth_block = bar if birth_block is None else min(birth_block, bar)
        if neu.get("validator_permit"):
            validator_count += 1
            c = neu.get("consensus") or 0
            consensus_sum += c
            validator_consensus[neu.get("uid")] = c
            if c > 0:
                consensus_pos += 1
            if neu.get("active") and (block - (neu.get("last_update") or 0)) > STALE_BLOCKS:
                stale_validators += 1
            if (neu.get("incentive") or 0) > 0:
                incentive_pos += 1
        else:
            # Miner share: NO active filter (see module docstring).
            miner_em += em
        if neu.get("coldkey") == owner_cold or neu.get("hotkey") == owner_hot:
            owner_em += em

    per_block_em = total_em / tempo if tempo else 0
    miner_share = miner_em / total_em if total_em else 0.0
    owner_share = owner_em / total_em if total_em else 0.0
    mean_consensus = (consensus_sum / validator_count) if validator_count else 0.0
    stale_share = (stale_validators / validator_count) if validator_count else 0.0
    # Subnet-aggregate price proxy: sum(tao_stake) / sum(alpha_stake).
    # (Median-of-neurons is 0 for most subnets — measured 2026-12-09 —
    # so the aggregate is the only usable form.)
    price_proxy = (tao_stake / alpha_stake) if alpha_stake else None
    min_burn = hparams.get("min_burn")
    min_burn_frac = (min_burn / 1e9) if isinstance(min_burn, (int, float)) else None
    immunity = hparams.get("immunity_period")
    immunity_remaining = None
    if isinstance(immunity, (int, float)) and birth_block:
        immunity_remaining = immunity - (block - birth_block)
    # D1 mechanism fields (Phase 4): the emission on/off flag and the
    # owner/validator/miner split. Both are None when the payload does not
    # carry them (all frozen snapshots); detectors treat None as "no data"
    # and skip, never as a signal.
    raw_enabled = payload.get("emission_enabled")
    if raw_enabled is True or raw_enabled == 1 or (
            isinstance(raw_enabled, str) and raw_enabled.lower() in ("true", "1")):
        emission_enabled = True
    elif raw_enabled is False or raw_enabled == 0 or (
            isinstance(raw_enabled, str) and raw_enabled.lower() in ("false", "0")):
        emission_enabled = False
    else:
        emission_enabled = None
    emission_split = None
    ew = payload.get("emission_weights")
    shares = (ew or {}).get("shares") if isinstance(ew, dict) else None
    if isinstance(shares, dict) and shares:
        try:
            emission_split = {
                "owner": float(shares["owner"]),
                "validator": float(shares["validator"]),
                "miner": float(shares["miner"]),
            }
        except (KeyError, TypeError, ValueError):
            emission_split = None

    return {
        "netuid": netuid,
        "name": payload.get("name"),
        "tempo_index": tempo_index,
        "block": block,
        "sampled_at": sampled_at,
        "tempo": tempo,
        "n_neurons": len(neurons),
        "total_emission_rao": total_em,
        "per_block_emission_rao": per_block_em,
        "per_block_emission_tao": per_block_em / RAO_PER_TAO,
        "miner_share": miner_share,
        "burn_share": 1.0 - miner_share,
        "owner_share": owner_share,
        "validator_count": validator_count,
        "mean_consensus": mean_consensus,
        "consensus_positive": consensus_pos,
        "stale_validators": stale_validators,
        "stale_share": stale_share,
        "incentive_positive": incentive_pos,
        "total_stake_rao": total_stake,
        "price_proxy": price_proxy,
        "min_burn": min_burn_frac,
        "immunity_period": immunity,
        "immunity_remaining": immunity_remaining,
        "emission_enabled": emission_enabled,
        "emission_split": emission_split,
        "rich_weights": _rich_weights(payload.get("weights")),
        "bonds": payload.get("bonds") or {},
        "validator_consensus": validator_consensus,
        "per_uid_emission": per_uid_emission,
        "coldkey_stake": coldkey_stake,
    }


def build_series(by_net):
    """Turn raw snapshots into per-subnet feature series (sorted by tempo)."""
    series = {}
    for netuid, rows in by_net.items():
        feats = [extract_features(netuid, ti, blk, ts, p) for ti, blk, ts, p in rows]
        feats.sort(key=lambda f: f["tempo_index"])
        series[netuid] = feats
    return series
