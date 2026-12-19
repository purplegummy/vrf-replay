"""Aggregate checks on local vrfkit exports. No client, network or player IDs in reports."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

FIELDS = ["pos_x", "pos_y", "pos_z", "vel_x", "vel_y", "vel_z", "yaw", "pitch"]


def movement(root, bodies):
    table = pq.read_table(root / "movement.parquet")
    keep = np.isin(table["character_net_guid"].to_numpy(), list(bodies))
    cols = {
        k: table[k].to_numpy()[keep]
        for k in ["character_net_guid", "time_ms", "timestamp", *FIELDS]
    }
    return cols, len(table) - int(keep.sum())


def timing(cols, rounds):
    gaps, ticks, errors = [], [], []
    ids = cols["character_net_guid"]
    for body in np.unique(ids):
        mask = ids == body
        ms = cols["time_ms"][mask].astype("int64")
        gaps.append(np.diff(ms))
        ticks.append(np.diff(cols["timestamp"][mask].astype("int64")))
        for r in rounds:
            if r["planter_guid"] != body or r["plant_ms"] is None:
                continue
            age = r["plant_ms"] - ms
            valid = np.flatnonzero((age >= 0) & (age <= 100))
            if valid.size and all(r["plant_" + a] is not None for a in "xy"):
                i = valid[-1]
                errors.append(
                    float(np.hypot(*[cols["pos_" + a][mask][i] - r["plant_" + a] for a in "xy"]))
                )
    if not gaps:
        raise ValueError("No movement linked to manifest bodies")
    dt, tick = np.concatenate(gaps), np.concatenate(ticks)
    regular = dt[(dt > 0) & (dt <= 15) & (tick == 1)]
    return dict(
        rows=len(ids),
        bodies_seen=len(gaps),
        transitions=len(dt),
        same_ms=int(np.count_nonzero(dt == 0)),
        backwards_ms=int(np.count_nonzero(dt < 0)),
        gaps_over_100ms=int(np.count_nonzero(dt > 100)),
        max_gap_ms=int(dt.max(initial=0)),
        consecutive_ticks=int(np.count_nonzero(tick == 1)),
        short_single_tick_steps=len(regular),
        short_step_hz=round(1000 / float(regular.mean()), 3) if regular.size else None,
        nonfinite_values=sum(int((~np.isfinite(cols[k])).sum()) for k in FIELDS),
        plants_with_recent_xy=len(errors),
        median_plant_xy_error=float(np.median(errors)) if errors else None,
        max_plant_xy_error=max(errors, default=None),
    )


def keys(guid, ms, tick):
    return np.rec.fromarrays([guid, ms, tick], names="body,ms,tick", formats="i8,i8,i8")


def unique_indices(k):
    _, idx, counts = np.unique(k, return_index=True, return_counts=True)
    return idx[counts == 1]


def compare(cols, path, bodies):
    # C# writes batches in a different order. Packet indices differ between parsers.
    import pyarrow as pa
    import pyarrow.json as pj

    vector = pa.struct([(a, pa.float64()) for a in "xyz"])
    schema = pa.schema(
        [(k, pa.int64()) for k in ("shooter_character_net_guid", "time_ms", "timestamp")]
        + [
            ("position", vector),
            ("velocity", vector),
            ("yaw", pa.float64()),
            ("pitch", pa.float64()),
        ]
    )
    chunks = []
    for batch in pj.open_json(
        path,
        parse_options=pj.ParseOptions(explicit_schema=schema, unexpected_field_behavior="ignore"),
    ):
        if not batch.num_rows:
            continue

        def col(name, batch=batch):
            return batch.column(name).to_numpy(zero_copy_only=False)

        guid = col("shooter_character_net_guid")
        keep = np.isin(guid, list(bodies))
        coords = [
            batch.column(name).field(a).to_numpy(zero_copy_only=False)
            for name in ("position", "velocity")
            for a in "xyz"
        ]
        chunks.append(
            np.column_stack(
                [guid, col("time_ms"), col("timestamp"), *coords, col("yaw"), col("pitch")]
            )[keep]
        )
    other = np.concatenate(chunks)
    left = keys(cols["character_net_guid"], cols["time_ms"], cols["timestamp"])
    right = keys(*other[:, :3].T)
    li, ri = unique_indices(left), unique_indices(right)
    _, a, b = np.intersect1d(left[li], right[ri], assume_unique=True, return_indices=True)
    result = dict(csharp_rows=len(right), rust_unique=len(li), csharp_unique=len(ri), paired=len(a))
    extra = left[li[np.setdiff1d(np.arange(len(li)), a)]]
    matched = left[li[a]]
    result["extra_at_matched_body_ms"] = int(
        np.isin(extra.body * 2**32 + extra.ms, matched.body * 2**32 + matched.ms).sum()
    )
    result["rust_only_by_minute"] = dict(sorted(Counter((extra["ms"] // 60000).tolist()).items()))
    for name, fields in [
        ("position", FIELDS[:3]),
        ("velocity", FIELDS[3:6]),
        ("angles", FIELDS[6:]),
    ]:
        diff = np.column_stack([cols[k][li[a]] - other[ri[b], 3 + FIELDS.index(k)] for k in fields])
        if name == "angles":
            diff = (diff + 180) % 360 - 180
        result[name + "_within_0.01"] = int((np.abs(diff) <= 0.01).all(axis=1).sum())
    return result


def audit(root, csharp=None):
    def load(name):
        return json.loads((root / (name + ".json")).read_text(encoding="utf8"))

    def rows(name, *columns):
        return pq.read_table(root / (name + ".parquet"), columns=list(columns) or None).to_pylist()

    m = load("manifest")
    bodies = {g for player in m["players"] for g in player["character_net_guids"]}
    subjects = {p["subject"] for p in m["players"] if p["subject"]}
    classes = {
        r["actor_net_guid"]
        for r in rows("actors", "actor_net_guid", "class_path")
        if r["actor_net_guid"] in bodies and (r["class_path"] or "").startswith("/Game/Characters/")
    }
    cols, excluded = movement(root, bodies)
    rounds = rows("rounds")
    event_rows = rows("events", "group", "time1")
    events = Counter(r["group"] for r in event_rows)
    damage = rows("damage_events", "victim_subject", "damager_subject", "killed", "time_ms")
    victims = [r for r in damage if r["victim_subject"] in subjects]
    deaths = sorted(r["time1"] for r in event_rows if r["group"] == "characterDeath")
    fatal = sorted(r["time_ms"] for r in victims if r["killed"])
    smoke = pq.read_table(
        root / "fields.parquet",
        columns=["field_name"],
        filters=[("field_name", "=", "MulticastAddSmokeScreenPoint.Translation")],
    )
    snapshots = load("economy")["round_snapshots"]
    expected = {(s, r["round_number"]) for s in subjects for r in rounds}
    seen = {(r["subject"], r["round_number"]) for r in snapshots}
    casts = load("ability_stats")["casts"]
    life = load("ability_lifecycle")["records"]
    report = dict(
        build=m["replay_build"],
        duration_ms=m["duration_ms"],
        smoke_screen_translation_fields=len(smoke),
        max_ordered_death_delta_ms=max(
            (abs(x - y) for x, y in zip(deaths, fatal, strict=True)), default=None
        )
        if len(fatal) == len(deaths)
        else None,
        malformed=m["stats"]["malformed_packet_count"],
        subjects=len(subjects),
        manifest_bodies=len(bodies),
        character_classes_linked=len(classes),
        excluded_rows=excluded,
        movement=timing(cols, rounds),
        rounds=len(rounds),
        rounds_with_winner=sum(r["winning_team"] is not None for r in rounds),
        events=events,
        kill_pairs=load("kill_ledger")["counts"]["matched_pairs"]
        if (root / "kill_ledger.json").exists()
        else None,
        damage_rows=len(damage),
        player_victims=len(victims),
        player_killing_blows=sum(bool(r["killed"]) for r in victims),
        damage_both_players=sum(r["damager_subject"] in subjects for r in victims),
        expected_snapshots=len(expected),
        matched_snapshots=len(expected & seen),
        incomplete_round_indices=sorted({i for _, i in expected - seen}),
        casts=len(casts),
        casts_linked=sum(r["player_uuid"] in subjects for r in casts),
        lifecycle=len(life),
        lifecycle_linked=sum(r["linked_player_subject"] in subjects for r in life),
    )
    if csharp:
        report["comparison"] = compare(cols, csharp, bodies)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--csharp", type=Path, help="Same replay's movement.ndjson")
    args = parser.parse_args()
    print(json.dumps(audit(args.export, args.csharp), indent=2, allow_nan=False))
