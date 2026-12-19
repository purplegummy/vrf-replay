"""Offline audit of the unchanged spacing detector. No player identifiers in reports."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

if __package__:
    from .trade_review import trade_reviews
else:
    from trade_review import trade_reviews


def read(root, name):
    return json.loads((root / (name + ".json")).read_text(encoding="utf8"))


def audit(root):
    def rows(name, *cols):
        return pq.read_table(root / (name + ".parquet"), columns=list(cols) or None).to_pylist()

    m = read(root, "manifest")
    ids = {r["subject"]: r["character_net_guid"] for r in m["players"]}
    bodies = set(ids.values())
    rounds = rows("rounds")
    if (
        len(bodies) != 10
        or len(ids) != 10
        or not rounds
        or any(r["buy_end_ms"] is None or r["post_round_ms"] is None for r in rounds)
    ):
        raise ValueError("missing roster or round times")
    actors = {
        r["actor_net_guid"]: r["class_path"].split(".")[-1]
        for r in rows("actors", "actor_net_guid", "class_path")
        if r["class_path"]
    }
    fields = pq.read_table(
        root / "fields.parquet",
        columns=["actor_net_guid", "field_name", "time_ms", "value_i64", "value_str"],
        filters=[("field_name", "in", ["Owner", "OriginalBuyerTeam", "NewCurrentEquippable"])],
    ).to_pylist()
    owner = {}
    original = {}
    equips = defaultdict(list)
    for f in fields:
        g = f["actor_net_guid"]
        if f["field_name"] == "NewCurrentEquippable":
            equips[g].append((f["time_ms"], f["value_i64"]))
        if f["time_ms"] > rounds[0]["buy_end_ms"] or actors.get(g) != "BasePistol_C":
            continue
        if f["field_name"] == "Owner" and f["value_i64"] in bodies:
            owner.setdefault(g, f["value_i64"])
        if f["field_name"] == "OriginalBuyerTeam":
            original.setdefault(g, f["value_str"])
    team = {}
    for g in sorted(original, key=lambda g: g):
        if g in owner:
            team.setdefault(owner[g], original[g])
    if Counter(team.values()) != {"Red": 5, "Blue": 5} or any(
        r["planter_guid"] and team.get(r["planter_guid"]) != r["attacker_team"] for r in rounds
    ):
        raise ValueError("unverified team partition")
    if (
        (root / "review.json").exists()
        and read(root, "review")["teams"]
        and read(root, "review")["teams"] != {str(g): x for g, x in team.items()}
    ):
        raise ValueError("team mismatch")
    hits = []
    from bisect import bisect_right

    for h in rows(
        "damage_events", "victim_subject", "damager_subject", "time_ms", "weapon_net_guid", "killed"
    ):
        v = ids.get(h["victim_subject"])
        k = ids.get(h["damager_subject"])
        if v is None:
            continue
        hist = equips[k]
        i = bisect_right(hist, h["time_ms"], key=lambda x: x[0]) - 1
        hits.append(
            dict(
                t=h["time_ms"],
                body=v,
                source=k,
                killed=h["killed"],
                held_matches=bool(
                    i >= 0 and h["weapon_net_guid"] and h["weapon_net_guid"] == hist[i][1]
                ),
            )
        )
    fatal = sorted([h for h in hits if h["killed"]], key=lambda h: h["t"])
    markers = sorted(
        r["time1"] for r in rows("events", "time1", "group") if r["group"] == "characterDeath"
    )
    if len(markers) != len(fatal) or any(
        abs(h["t"] - ms) > 30 for h, ms in zip(fatal, markers, strict=True)
    ):
        raise ValueError("death timing mismatch")
    casts = read(root, "ability_stats")["casts"]
    if not casts:
        raise ValueError("missing casts")
    tab = pq.read_table(
        root / "movement.parquet", columns=["time_ms", "character_net_guid", "pos_x", "pos_y"]
    )
    times = tab["time_ms"].to_numpy().astype(np.int64)
    tracks = {}
    for g in bodies:
        mask = tab["character_net_guid"].to_numpy() == g
        tracks[g] = np.column_stack(
            [times[mask], tab["pos_x"].to_numpy()[mask] / 100, tab["pos_y"].to_numpy()[mask] / 100]
        )
    found = []
    skipped = 0
    checked = 0
    for r in rounds:
        a, b = r["buy_end_ms"], r["post_round_ms"]
        kills = [
            dict(t=ms - a, kind="kill", who=h["source"], victim=h["body"])
            for ms, h in zip(markers, fatal, strict=True)
            if a <= ms <= b
        ]
        if len({e["victim"] for e in kills}) != len(kills) or any(
            e["who"] not in bodies or team[e["who"]] == team[e["victim"]] for e in kills
        ):
            skipped += 1
            continue
        events = kills + [
            dict(kind="cast", t=round(c["cast_time"] * 1000), who=ids.get(c["player_uuid"]))
            for c in casts
            if c["round"] == r["round_number"] and c["round_phase"] == 4
        ]
        if r["plant_ms"] is not None:
            events.append(dict(kind="spike", t=r["plant_ms"] - a))
        players = {}
        for g, pts in tracks.items():
            lo, hi = np.searchsorted(pts[:, 0], [a, b + 1])
            segment = pts[lo:hi].copy()
            segment[:, 0] -= a
            players[g] = dict(
                side=team[g],
                dead=[[e["t"], b - a + 1] for e in kills if e["victim"] == g],
                points=segment,
            )
        local = [dict(h, t=h["t"] - a) for h in hits if a <= h["t"] <= b]
        checked += len(kills)
        for item in trade_reviews(players, events, local, b - a):
            lead = item.pop("lead")
            buddy = item.pop("buddy")
            item.update(
                round=r["round_number"] + 1,
                side="ATK" if team[lead] == r["attacker_team"] else "DEF",
                pair=[actors[g].split("_PC")[0] for g in [lead, buddy]],
            )
            traces = []
            for g in (lead, buddy):
                pts = players[g]["points"]
                idx = (
                    np.searchsorted(
                        pts[:, 0],
                        item["contact"] + np.array([-4000, -3000, -1500, -1]),
                        side="right",
                    )
                    - 1
                )
                traces.append(pts[idx, 1:].round(1).tolist())
            item["xy"] = traces
            found.append(item)
    return dict(
        build=m["replay_build"].split("-")[-1],
        map=m["level_names_and_times"][0]["name"].split("/")[-1],
        rounds=len(rounds),
        skipped=skipped,
        checked=checked,
        found=found,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    roots = [args.base / f"test{i}" for i in range(4)] + sorted(
        (p for p in (args.base / "trade-corpus").glob("m[0-9]*") if p.is_dir()),
        key=lambda p: int(p.name[1:]),
    )
    seen = set()
    for root in roots:
        if not (root / "ability_stats.json").exists():
            continue
        guid = tuple(read(root, "manifest")["guid"])
        if guid in seen:
            continue
        seen.add(guid)
        out = root / "spacing-audit.json"
        try:
            result = read(root, "spacing-audit") if out.exists() else audit(root)
            out.write_text(json.dumps(result, indent=2), encoding="utf8")
            print(
                root.name,
                result["rounds"],
                result["skipped"],
                result["checked"],
                len(result["found"]),
                flush=True,
            )
        except (ValueError, KeyError, FileNotFoundError) as exc:
            print(root.name, str(exc)[:72])
