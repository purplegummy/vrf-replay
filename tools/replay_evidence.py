"""Normalize vrfkit evidence for review. Time is absolute replay ms, keys are local body IDs."""

import argparse
import json
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq


def packed_ref(raw, bits):
    """Read a single Unreal packed reference only when the full field agrees."""
    if (
        not raw
        or bits != 8 * len(raw)
        or len(raw) > 5
        or raw[-1] & 1
        or any(not x & 1 for x in raw[:-1])
    ):
        return None
    return sum((x >> 1) << (7 * i) for i, x in enumerate(raw))


def teams(players, fields, net):
    components = {}
    assigned = {}
    for row in fields:
        key = row["actor_net_guid"]
        if row["field_name"] == "TeamComponent" and row["group_path"].endswith(".BaseTeamState"):
            dest = components
        elif row["field_name"] == "AssignedTeamState" and row["group_path"].endswith(
            ".BombPlayerState_C"
        ):
            dest = assigned
        else:
            continue
        ref = packed_ref(row["raw_bits"], row["bit_count"])
        if ref is None or dest.setdefault(key, ref) != ref:
            return {}
    output = {}
    for r in players:
        ref = components.get(assigned.get(r["actor_net_guid"]))
        path = net.get(ref, {}).get("path")
        if path not in ("BlueTeam", "RedTeam"):
            return {}
        output[r["character_net_guid"]] = path.removesuffix("Team")
    return output if Counter(output.values()) == {"Blue": 5, "Red": 5} else {}


def life_records(observations, bodies, net, actors):
    for obs in observations:
        ident = obs["identity"]
        body = ident["actor_net_guid"]
        state = obs["section_state"]
        if body not in bodies or not state.get("eligible_for_state_comparison"):
            continue
        for s in state["sections"]:
            ref = s["changed_component_ref"]
            owner = net.get(ref, {}).get("outer_net_guid")
            kind = s["changed_component_path"]
            label = {
                "HealthDamageSection": "hp",
                "ShieldDamageSection": "shield",
                "OverhealDamageSection": "overheal",
            }.get(kind)
            item = actors.get(owner)
            if kind == "AttachedDamageSection" and item in {
                "HeavyArmorItem_C",
                "LightArmorItem_C",
                "PlasmaArmorItem_C",
            }:
                label = "armor"
            if label and s["life_result"] is not None:
                yield dict(
                    ms=ident["time_ms"],
                    body=body,
                    kind=label,
                    value=s["life_result"],
                    component=ref,
                    route=obs["route"],
                    item=item if label == "armor" else None,
                )


def derive(root):
    def read(name):
        return json.loads((root / (name + ".json")).read_text(encoding="utf8"))

    def rows(name, *cols):
        return pq.read_table(root / (name + ".parquet"), columns=list(cols) or None).to_pylist()

    m = read("manifest")
    players = m["players"]
    ids = {r["subject"]: r["character_net_guid"] for r in players}
    bodies = set(ids.values())
    net = {r["net_guid"]: r for r in rows("net_guids")}
    actors = {
        r["actor_net_guid"]: r["class_path"].split(".")[-1]
        for r in rows("actors", "actor_net_guid", "class_path")
        if r["class_path"]
    }
    fields = pq.read_table(
        root / "fields.parquet",
        columns=[
            "field_name",
            "group_path",
            "time_ms",
            "actor_net_guid",
            "value_i64",
            "raw_bits",
            "bit_count",
        ],
        filters=[
            (
                "field_name",
                "in",
                [
                    "TeamComponent",
                    "AssignedTeamState",
                    "NewCurrentEquippable",
                    "CurrentTemporaryCharges",
                ],
            )
        ],
    ).to_pylist()
    sides = teams(players, fields, net)
    life = list(life_records(read("sections")["observations"], bodies, net, actors))
    fight = read("gunfight_state")
    names = {
        r["equippable_net_guid"]: r["equippable_name"]
        for r in fight["state_transitions"]
        if r["equippable_name"]
    }
    equipment = []
    charges = []
    histories = defaultdict(list)
    for r in fields:
        g = r["actor_net_guid"]
        ref = r["value_i64"]
        ms = r["time_ms"]
        if r["field_name"] == "CurrentTemporaryCharges":
            charges.append(dict(ms=ms, actor=g, value=ref, source=actors.get(g)))
        if (
            g not in bodies
            or r["field_name"] != "NewCurrentEquippable"
            or not r["group_path"].endswith(".AresInventory")
        ):
            continue
        cls = actors.get(ref, "")
        name = names.get(ref)
        if not name and cls.startswith("Ability_"):
            name = "Ability"
        equipment.append(dict(ms=ms, body=g, ref=ref, label=name, actor_class=cls))
        histories[g].append((ms, ref))
    ammo = [
        dict(
            ms=r["time_ms"],
            body=ids[r["subject"]],
            ref=r["equippable_net_guid"],
            resource=r["resource"],
            value=r["amount"],
        )
        for r in fight["ammo"]
        if r["subject"] in ids
    ]
    hits = []
    for r in rows("damage_events"):
        victim = ids.get(r["victim_subject"])
        source = ids.get(r["damager_subject"])
        if victim is None:
            continue
        ms = r["time_ms"]
        seq = histories[source]
        idx = bisect_right(seq, ms, key=lambda x: x[0]) - 1
        ref = r["weapon_net_guid"]
        agrees = seq[idx][1] == ref if idx >= 0 and ref and seq[idx][1] else None
        hits.append(
            dict(
                ms=ms,
                body=victim,
                source=source,
                weapon=r["weapon_name"],
                weapon_ref=ref,
                held_matches=agrees,
                killed=r["killed"],
                taken=r["damage_taken"],
                bone=r["bone"],
                wallbang=r["wallbang"],
                zoomed=r["is_zoomed"],
            )
        )
    blinds = [
        dict(
            ms=r["time_ms"],
            body=ids[r["target_subject"]],
            initial_duration=r["values"].get("InitialDuration"),
        )
        for r in read("player_effects")["records"]
        if r["kind"] == "blind_update" and r["target_subject"] in ids
    ]
    possession = [
        dict(start=r["from_ms"], end=r["to_ms"], body=r["carrier_pawn_guid"], kind=r["holder_kind"])
        for r in rows("spike_carrier")
    ]
    effects = rows(
        "active_effects",
        "effect_type",
        "actor_kind",
        "agent",
        "open_ms",
        "close_ms",
        "spawn_x",
        "spawn_y",
        "spawn_z",
    )
    zeros = Counter((r["body"], r["ms"]) for r in life if r["kind"] == "hp" and r["value"] == 0)
    fatal = Counter((h["body"], h["ms"]) for h in hits if h["killed"])
    stats = dict(
        build=m["replay_build"],
        teams=len(sides),
        life=Counter(r["kind"] for r in life),
        zero_hp=zeros.total(),
        fatal=fatal.total(),
        same_body_ms=(zeros & fatal).total(),
        equips=len(equipment),
        ammo=len(ammo),
        blinds=len(blinds),
        temporary_charge_updates=len(charges),
        carrier_intervals=sum(r["body"] in bodies for r in possession),
        smoke_objects=sum(
            r["effect_type"] == "smoke" and r["actor_kind"] in {"game_object", "zone"}
            for r in effects
        ),
        held_matches=sum(h["held_matches"] is True for h in hits),
        held_mismatches=Counter(
            h["weapon"] or "unknown" for h in hits if h["held_matches"] is False
        ),
    )
    return dict(
        stats=stats,
        teams=sides,
        life=life,
        equipment=equipment,
        charges=charges,
        ammo=ammo,
        hits=hits,
        blinds=blinds,
        possession=possession,
        effects=effects,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, nargs="+")
    for root in parser.parse_args().export:
        result = derive(root)
        (root / "review.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")
        print(json.dumps(result["stats"]))
