"""Review selection only. All positions are horizontal metres. Times are round ms."""

from bisect import bisect_right
from math import dist

LOOKBACK = 4000
TRADE_MS = 3000


def position(points, at):
    i = bisect_right(points, at, key=lambda p: p[0]) - 1
    if i < 0 or at - points[i][0] > 100:
        return None
    return points[i][1:3]


def trade_reviews(players, events, hits, duration):
    """Find widening gaps before a short duel, including counterexamples with a return kill."""
    kills = sorted((e for e in events if e["kind"] == "kill"), key=lambda e: e["t"])
    for kill in kills:
        death, lead, enemy = kill["t"], kill["victim"], kill["who"]
        fatal = [
            h
            for h in hits
            if h["killed"]
            and h["body"] == lead
            and h["source"] == enemy
            and abs(h["t"] - death) <= 30
            and h["held_matches"] is True
        ]
        if len(fatal) != 1:
            continue
        # First recorded damage in this duel is only a proxy for engagement onset.
        contact = min(
            [death]
            + [
                h["t"]
                for h in hits
                if death - 2500 <= h["t"] <= death and {h["source"], h["body"]} == {lead, enemy}
            ]
        )
        if (
            contact < LOOKBACK
            or contact >= 85000
            or any(e["kind"] == "spike" and e["t"] <= death for e in events)
        ):
            continue
        start = contact - LOOKBACK
        side = players[lead]["side"]
        allies = [g for g, p in players.items() if p["side"] == side and g != lead]

        def out(g, a, b):
            return any(lo <= b and hi > a for lo, hi in players[g]["dead"])

        if out(lead, start, death - 1):
            continue
        others = [g for g in allies if not out(g, contact, contact)]
        if not others:
            continue

        def pos(g, at):
            return position(players[g]["points"], at)

        times = [start, contact - 3000, contact - 1500, contact - 1]
        if any(pos(g, t) is None for g in [lead, *others] for t in times):
            continue
        if min(dist(pos(lead, times[-1]), pos(g, times[-1])) for g in others) < 9:
            continue
        candidates = []
        for buddy in others:
            if out(buddy, start, death):
                continue
            gaps = [dist(pos(lead, t), pos(buddy, t)) for t in times]
            if max(gaps[:2]) > 6 or not gaps[1] < gaps[2] < gaps[3] or gaps[3] - gaps[1] < 5:
                continue
            a, b = pos(lead, times[1]), pos(lead, times[-1])
            c, d = pos(buddy, times[1]), pos(buddy, times[-1])
            # The lead moved ahead. Avoid attributing a teammate's retreat to them.
            if dist(a, b) < 7 or dist(a, b) > 18 or dist(b, d) < dist(a, d) + 3:
                continue
            if sum((y - x) * (v - u) for x, y, u, v in zip(a, b, c, d, strict=True)) < 0:
                continue
            pair = {lead, buddy}
            if any(
                e["kind"] == "cast" and e["who"] in pair and start <= e["t"] <= death
                for e in events
            ):
                continue
            if any(
                start <= h["t"] < contact and pair.intersection([h["body"], h["source"]])
                for h in hits
            ):
                continue
            if any(
                contact <= h["t"] <= death
                and buddy in (h["body"], h["source"])
                and enemy not in (h["body"], h["source"])
                for h in hits
            ):
                continue
            candidates.append((gaps[1], buddy, gaps[3]))
        if not candidates:
            continue
        prior, buddy, gap = min(candidates)
        follow = next(
            (
                k
                for k in kills
                if death < k["t"] <= death + TRADE_MS
                and k["victim"] == enemy
                and k["who"] in allies
            ),
            None,
        )
        if follow and follow["who"] != buddy:
            continue
        if not follow and death + TRADE_MS > duration:
            continue
        if not follow and any(
            contact <= h["t"] <= death + TRADE_MS and h["body"] == enemy and h["source"] in allies
            for h in hits
        ):
            continue
        yield dict(
            lead=lead,
            buddy=buddy,
            contact=contact,
            death=death,
            prior=round(prior, 1),
            gap=round(gap, 1),
            trade=follow["t"] - death if follow else None,
        )
