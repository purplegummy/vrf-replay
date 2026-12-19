"""Visibility evidence for replay review. An override does not imply direct sight."""

import re
from collections import defaultdict
from functools import lru_cache

import cv2
import numpy as np
import pyarrow.parquet as pq


@lru_cache(maxsize=4)
def wall_mask(path):
    """Alternating horizontal open spans. The map artwork is a 2D proxy."""
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None or image.shape != (1024, 1024, 4):
        raise ValueError("Expected a 1024px RGBA map")
    mask = np.rot90(image[:, :, 3] > 100, -1)
    return [np.flatnonzero(np.diff(line, prepend=False, append=False)).tolist() for line in mask]


def intervals(rows, teams):
    # The parent contains a packed length. Child rows update changed indices only.
    state = defaultdict(dict)
    pending = defaultdict(dict)
    active = {}
    for r in rows:
        g = r["actor_net_guid"]
        if g not in teams:
            continue
        name = r["field_name"]
        match = re.fullmatch(r"VisibleCharacterOverrides\[(\d+)\]\.VisibleCharacterOverrides", name)
        if match:
            pending[g][int(match[1])] = r["value_i64"]
        if name != "VisibleCharacterOverrides":
            continue
        raw = r["raw_bits"]
        changes = pending.pop(g, {})
        if not raw or raw[0] & 1 or raw[0] > 20:
            state[g] = {}
            for key in list(active):
                if key[0] == g:
                    del active[key]
            continue
        size = raw[0] >> 1
        old = set(state[g].values())
        state[g].update(changes)
        state[g] = {k: v for k, v in state[g].items() if k < size}
        new = set(state[g].values())
        ms = r["time_ms"]
        for target in old - new:
            start = active.pop((g, target), None)
            if start is not None and ms > start:
                yield (g, target, start, ms)
        for target in new - old:
            if target in teams and teams[target] != teams[g]:
                active[g, target] = ms


@lru_cache(maxsize=4)
def vision_windows(root):
    import json

    teams = {
        int(g): s
        for g, s in json.loads((root / "review.json").read_text(encoding="utf8"))["teams"].items()
    }
    rows = pq.read_table(
        root / "fields.parquet",
        columns=["time_ms", "actor_net_guid", "field_name", "value_i64", "raw_bits"],
        filters=[("group_path", "=", "/Script/ShooterGame.ShooterCharacterVisionComponent")],
    ).to_pylist()
    return list(intervals(rows, teams))


def ability_intel(casts, ids, players, r, windows):
    """Retain effect reports separately from independently timed per-observer overrides."""
    start, end = r["buy_end_ms"], r["post_round_ms"]
    stats = []
    labels = {
        "EnemiesRevealed": "Reveal",
        "EnemiesSpotted": "Spot",
        "EnemiesMarked": "Mark",
        "EnemiesBlinded": "Blind",
        "EnemiesNearsighted": "Nearsight",
        "AlliesBlinded": "Ally blind",
    }
    for c in casts:
        if c["round"] != r["round_number"]:
            continue
        who = ids.get(c["player_uuid"])
        if who not in players:
            continue
        for effect in c["effects"]:
            kind = labels.get(effect["localized_stat"])
            if not kind or effect["time"] is None:
                continue
            ms = round(effect["time"] * 1000)
            if (
                ms < 0
                or ms > end - start
                or (c["round_phase"] == 4 and ms + 50 < c["cast_time"] * 1000)
            ):
                continue
            for q in effect["affected_targets"]:
                target = ids.get(q["subject"])
                if target not in players:
                    continue
                if (players[target]["side"] == players[who]["side"]) != (kind == "Ally blind"):
                    continue
                stats.append(dict(t=ms, who=who, target=target, label=kind, slot=c["slot"]))
    result = []
    for observer, target, a, b in windows:
        if not start <= a < end:
            continue
        links = [
            x
            for x in stats
            if x["label"] == "Reveal"
            and x["target"] == target
            and abs(x["t"] - (a - start)) <= 1000
            and players[x["who"]]["side"] == players[observer]["side"]
        ]
        result.append(
            dict(
                observer=observer,
                target=target,
                start=a - start,
                end=min(b, end) - start,
                caster=links[0]["who"] if len(links) == 1 else None,
            )
        )
    return dict(effects=sorted(stats, key=lambda x: x["t"]), overrides=result)
