"""Build an anonymized Haven opener or a navigable full Haven match."""

import argparse
import base64
import json
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

if __package__:
    from .replay_vision import ability_intel, vision_windows, wall_mask
    from .support_time import Radar, support_reviews
else:
    from replay_vision import ability_intel, vision_windows, wall_mask
    from support_time import Radar, support_reviews

SLOTS = {3: "Grenade", 4: "Ability1", 5: "Ability2", 9: "Ultimate"}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def project(level, x, y):
    # Turn the API image clockwise so attack starts at the bottom.
    return [
        round(1 - (x * level["yMultiplier"] + level["yScalarToAdd"]), 6),
        round(y * level["xMultiplier"] + level["xScalarToAdd"], 6),
    ]


def icon(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def track(table, body, start, end, level):
    rows = table.filter(np.asarray(table["character_net_guid"]) == body).to_pydict()
    times = np.asarray(rows["time_ms"], dtype=np.int64) - start
    if (
        not len(times)
        or times[0] > 100
        or end - start - times[-1] > 100
        or np.diff(times).max(initial=0) > 100
        or np.any(np.diff(times) < 0)
    ):
        raise ValueError("Incomplete or unordered live movement")
    # Retain the last tick of each batch. Display interpolates at screen refresh.
    indices = np.flatnonzero(np.r_[np.diff(times) > 0, True])
    return [
        [
            int(times[i]),
            *project(level, rows["pos_x"][i], rows["pos_y"][i]),
            round(rows["yaw"][i], 2),
            round((rows["pitch"][i] + 180) % 360 - 180, 2),
        ]
        for i in indices
    ]


def life_windows(deaths, health, end):
    """Pair successive deaths only when a zero-to-positive HP reset corroborates revival."""
    windows = []
    for i, death in enumerate(deaths):
        resume = None
        if i + 1 < len(deaths):
            zero = next((ms for ms, hp in health if hp == 0 and abs(ms - death) <= 30), None)
            if zero is not None:
                resume = next(
                    (ms for ms, hp in health if zero < ms < deaths[i + 1] and hp > 0), None
                )
            if resume is None:
                raise ValueError("Repeated death without a verified health reset")
        windows.append([death, resume if resume is not None else end + 1])
    return windows


def build(root, index=0, shared=False):
    assets = root.parent
    manifest = read(root / "manifest.json")
    level = next(m for m in read(assets / "maps.json")["data"] if m["displayName"] == "Haven")
    if manifest["level_names_and_times"][0]["name"] != level["mapUrl"]:
        raise ValueError("This preview requires Haven")
    roster = {a["developerName"]: a for a in read(assets / "agents.json")["data"]}
    ids = {r["subject"]: r["character_net_guid"] for r in manifest["players"]}
    actors = {
        r["actor_net_guid"]: r["class_path"].split("/")[3]
        for r in pq.read_table(
            root / "actors.parquet", columns=["actor_net_guid", "class_path"]
        ).to_pylist()
        if r["actor_net_guid"] in ids.values()
        and (r["class_path"] or "").startswith("/Game/Characters/")
    }
    if len(actors) != 10:
        raise ValueError("Need ten resolved character bodies")
    rounds = pq.read_table(root / "rounds.parquet").to_pylist()
    r = rounds[index]
    start, end = r["buy_end_ms"], r["post_round_ms"]
    evidence = read(root / "review.json")
    teams = evidence["teams"]
    if not teams or r["attacker_team"] not in {"Red", "Blue"}:
        raise ValueError("Missing verified teams")
    events = []
    deaths = defaultdict(list)
    for k in read(root / "kill_ledger.json")["death_events"]:
        if start <= k["time1"] <= end:
            g = k["killer_identity"]["pawn_ref"]
            v = k["victim_identity"]["pawn_ref"]
            if g not in actors or v not in actors:
                raise ValueError("Unresolved kill in preview")
            deaths[v].append(k["time1"] - start)
            hits = [
                h
                for h in evidence["hits"]
                if h["killed"]
                and h["body"] == v
                and h["source"] == g
                and abs(k["time1"] - h["ms"]) <= 30
            ]
            weapon = hits[0]["weapon"] if len(hits) == 1 else None
            events.append(dict(t=k["time1"] - start, kind="kill", who=g, victim=v, weapon=weapon))
    casts = read(root / "ability_stats.json")["casts"]
    for c in casts:
        if c["round"] != r["round_number"] or c["round_phase"] != 4:
            continue
        ms = round(c["cast_time"] * 1000)
        if not 0 <= ms <= end - start:
            continue
        g = ids[c["player_uuid"]]
        names = {a["slot"]: a["displayName"] for a in roster[actors[g]]["abilities"]}
        events.append(
            dict(
                t=ms,
                kind="cast",
                who=g,
                slot=c["slot"],
                label=names.get(SLOTS.get(c["slot"]), f"Slot {c['slot']}"),
            )
        )
    for key, label in [("plant", "Spike planted"), ("defuse", "Spike defused")]:
        if r[key + "_ms"] is not None:
            events.append(
                dict(
                    t=r[key + "_ms"] - start,
                    kind="spike",
                    label=label,
                    who=r["planter_guid"] if key == "plant" else r["defuser_guid"],
                )
            )
    if r["explode_ms"] is not None:
        events.append(
            dict(t=r["explode_ms"] - start, kind="spike", label="Spike detonated", who=None)
        )
    movement = pq.read_table(
        root / "movement.parquet",
        columns=["time_ms", "character_net_guid", "pos_x", "pos_y", "yaw", "pitch"],
        filters=[("time_ms", ">=", start), ("time_ms", "<=", end)],
    )
    players = {}
    images = {}
    for g, dev in actors.items():
        name = roster[dev]["displayName"]
        images[name] = name + ".png" if shared else icon(assets / (name + ".png"))
        death = start + deaths[g][-1] if deaths[g] else end
        pts = track(
            movement.filter(np.asarray(movement["time_ms"]) <= death), g, start, death, level
        )
        players[g] = dict(name=name, points=pts)
        players[g]["side"] = "atk" if teams[str(g)] == r["attacker_team"] else "def"
        players[g]["equipment"] = [
            [x["ms"] - start, x["label"], x["ref"]]
            for x in evidence["equipment"]
            if x["body"] == g and r["start_ms"] <= x["ms"] <= end
        ]
        players[g]["hp"] = [
            [x["ms"] - start, x["value"]]
            for x in evidence["life"]
            if x["body"] == g and x["kind"] == "hp" and start <= x["ms"] <= end
        ]
        players[g]["dead"] = life_windows(deaths[g], players[g]["hp"], end - start)
        players[g]["ammo"] = [
            [x["ms"] - start, x["ref"], x["value"]]
            for x in evidence["ammo"]
            if x["body"] == g
            and x["resource"] == "MagazineAmmo"
            and r["start_ms"] <= x["ms"] <= end
        ]
    if any(
        players[e["who"]]["side"] == players[e["victim"]]["side"]
        for e in events
        if e["kind"] == "kill"
    ):
        raise ValueError("Team assignments conflict with kill ledger")
    sites = {
        c["superRegionName"]: project(level, c["location"]["x"], c["location"]["y"])
        for c in level["callouts"]
        if c["regionName"] == "Site"
    }
    # Convert the display coordinates back to horizontal metres for distance comparisons.
    factors = [1 / (100 * abs(level[k])) for k in ("yMultiplier", "xMultiplier")]
    hits = [dict(h, t=h["ms"] - start) for h in evidence["hits"] if start <= h["ms"] <= end]
    mask = wall_mask(assets / "Haven.png")
    smokes = [
        dict(
            start=x["open_ms"] - start,
            end=x["close_ms"] - start,
            pos=project(level, x["spawn_x"], x["spawn_y"]),
        )
        for x in evidence["effects"]
        if x["effect_type"] == "smoke"
        and x["actor_kind"] in {"game_object", "zone"}
        and x["close_ms"] is not None
        and x["open_ms"] <= end
        and x["close_ms"] >= start
        and x["spawn_x"] is not None
        and x["spawn_y"] is not None
    ]
    reviews = list(
        support_reviews(players, events, hits, end - start, Radar(mask, factors[0]), smokes)
    )
    return dict(
        reviews=reviews,
        vision=ability_intel(casts, ids, players, r, vision_windows(root)),
        mask=mask,
        metres=factors,
        smokes=smokes,
        carriers=[
            [x["start"] - start, x["end"] - start, x["body"]]
            for x in evidence["possession"]
            if x["body"] in players
            and x["end"] is not None
            and x["start"] <= end
            and x["end"] >= start
        ],
        players=players,
        images=images,
        map="Haven.png" if shared else icon(assets / "Haven.png"),
        number=index + 1,
        total=len(rounds) if shared else 1,
        score=[
            sum(x["winning_team"] == team for x in rounds[:index])
            for team in (r["attacker_team"], "Red" if r["attacker_team"] == "Blue" else "Blue")
        ],
        exploded=r["explode_ms"] - start if r["explode_ms"] is not None else None,
        sites=sites,
        spike=project(level, r["plant_x"], r["plant_y"]) if r["plant_ms"] is not None else None,
        duration=end - start,
        outcome=r["winning_role"].title() + "s win",
        result=r["result"],
        events=sorted(events, key=lambda e: e["t"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--match", help="Viewer subfolder for a full Haven replay")
    parser.add_argument("--link-match", help="Link a full match from the original preview")
    args = parser.parse_args()
    template = Path(__file__).with_name("round_replay.html").read_text(encoding="utf8")
    template = template.replace(
        "__SIGHT_MODEL__", Path(__file__).with_name("sight.js").read_text(encoding="utf8")
    )
    output = args.export.parent / "viewer"
    link = ""
    if args.link_match:
        if not args.link_match.isalnum():
            parser.error("Invalid match name")
        link = f'<a href="{args.link_match}/index.html">Full match ↗</a>'
    elif args.match and (output / "index.html").exists():
        link = '<a href="../index.html">Original replay</a>'
    template = template.replace("__OTHER_MATCH__", link)
    count = 1
    if args.match:
        if not args.match.isalnum():
            parser.error("Use letters and numbers for the match name")
        output /= args.match
        count = pq.read_metadata(args.export / "rounds.parquet").num_rows
    output.mkdir(exist_ok=True, parents=True)
    pages = {}
    reviews = []
    for index in range(count):
        data = build(args.export, index, bool(args.match))
        if args.match and not index:
            for name in [data["map"], *data["images"].values()]:
                shutil.copyfile(args.export.parent / name, output / name)
        payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
        page = "index.html" if index == 0 else f"round{index + 1}.html"
        pages[page] = payload
        for slot in range(len(data["reviews"])):
            item = data["reviews"][slot]
            reviews.append(
                dict(
                    round=index + 1,
                    slot=slot,
                    lead=item["lead"],
                    time=item["contact"],
                    delay=item["plan"]["seconds"] if item["plan"] else None,
                )
            )
        print(page, len(data["events"]))
    template = template.replace("__TRADE_INDEX__", json.dumps(reviews))
    for page, payload in pages.items():
        (output / page).write_text(template.replace("__ROUND_DATA__", payload), encoding="utf8")
