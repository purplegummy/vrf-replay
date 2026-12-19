"""Offline support estimates. Square radar fractions, degrees and round milliseconds."""

from bisect import bisect_left
from heapq import heappop, heappush
from math import atan2, degrees, hypot

SPEED = 5.0  # m/s, illustrative assumptions, not fitted timings
TURN = 360  # degrees/s
LIMIT = 2.5
BURST = 3000
DIRECTIONS = [(x, y, hypot(x, y)) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
WEAPONS = set(
    "Classic Shorty Frenzy Ghost Sheriff Bandit Stinger Spectre Bucky Judge Bulldog Guardian Phantom Vandal Marshal Outlaw Operator Ares Odin Headhunter".split()
) | {"Compact Pistol", "Blade Storm", "Tour De Force"}


class Radar:
    def __init__(self, rows, metres):
        self.n = n = len(rows)
        self.scale = n / metres
        self.step = max(1, round(0.6 * self.scale))
        self.floor = []
        for runs in rows:
            row = bytearray(n)
            for a, b in zip(runs[::2], runs[1::2], strict=True):
                row[a:b] = bytes([1]) * (b - a)
            self.floor.append(row)

    def pixel(self, p):
        return int(p[0] * self.n), int(p[1] * self.n)

    def open(self, x, y):
        return 0 <= x < self.n and 0 <= y < self.n and self.floor[y][x]

    def line(self, x, y, u, v):
        # Check the full resolution mask even for coarse movement steps.
        dx, dy = u - x, v - y
        count = max(abs(dx), abs(dy))
        if not count:
            return True
        for i in range(1, count):
            if not self.floor[y + (dy * i + count // 2) // count][
                x + (dx * i + count // 2) // count
            ]:
                return False
        return True

    def support(self, pose, target, smoke):
        """Shortest estimated time to an open angle, with turning during travel."""
        start = self.pixel(pose)
        u, v = self.pixel(target)
        if not self.open(*start) or not self.open(u, v):
            return None
        radius2 = (4 * self.scale) ** 2
        if any((u - a) ** 2 + (v - b) ** 2 <= radius2 for a, b in smoke):
            return None
        queue = [(0, *start)]
        costs = {start: 0}
        best = LIMIT
        result = None
        while queue:
            elapsed, x, y = heappop(queue)
            if elapsed > best:
                break
            if elapsed > costs[x, y]:
                continue
            dx, dy = x - u, y - v
            length = dx * dx + dy * dy
            if length and self.line(u, v, x, y):
                for a, b in smoke:
                    f = min(1, max(0, ((a - u) * dx + (b - v) * dy) / length))
                    if (u + f * dx - a) ** 2 + (v + f * dy - b) ** 2 <= radius2:
                        break
                else:
                    turn = abs((degrees(atan2(-dy, -dx)) - pose[2] + 180) % 360 - 180) / TURN
                    if max(elapsed, turn) <= best:
                        best = max(elapsed, turn)
                        result = dict(
                            seconds=round(max(elapsed, turn), 3),
                            walk=round(elapsed * SPEED, 1),
                            turn=round(turn * TURN),
                            angle=[x / self.n, y / self.n],
                        )
            for i, j, d in DIRECTIONS:
                new = elapsed + d * self.step / self.scale / SPEED
                a, b = x + i * self.step, y + j * self.step
                if new > best or new >= costs.get((a, b), float("inf")) or not self.open(a, b):
                    continue
                if i and j and not (self.open(a, y) and self.open(x, b)):
                    continue
                if self.line(x, y, a, b):
                    costs[a, b] = new
                    heappush(queue, (new, a, b))
        return result


def before(p, t):
    if any(lo < t <= hi for lo, hi in p["dead"]):
        return None
    pts = p["points"]
    i = bisect_left(pts, t, key=lambda row: row[0]) - 1
    if i >= 0 and t - pts[i][0] <= 100:
        return pts[i][1:4]
    return None


def support_reviews(players, events, hits, duration, radar, smokes):
    last = {}
    kills = [e for e in events if e["kind"] == "kill"]
    for h in sorted(hits, key=lambda h: h["t"]):
        a, b, t = h["source"], h["body"], h["t"]
        if (
            a not in players
            or b not in players
            or players[a]["side"] == players[b]["side"]
            or not h["held_matches"]
            or h["weapon"] not in WEAPONS
            or h["wallbang"]
            or t < 100
        ):
            continue
        if h["killed"]:
            t = min(
                [t]
                + [
                    k["t"]
                    for k in kills
                    if k["victim"] == b and k["who"] == a and abs(k["t"] - t) <= 30
                ]
            )
        poses = {g: before(p, t) for g, p in players.items()}
        if not poses[a] or not poses[b]:
            continue
        fog = [radar.pixel(s["pos"]) for s in smokes if s["start"] <= t < s["end"]]
        for lead, enemy in ((b, a), (a, b)):
            if t - last.get((lead, enemy), -BURST) < BURST:
                continue
            last[lead, enemy] = t
            allies = [
                g
                for g, p in players.items()
                if g != lead and p["side"] == players[lead]["side"] and poses[g]
            ]
            if not allies:
                continue
            options = []
            for g in allies:
                plan = radar.support(poses[g], poses[enemy], fog)
                if plan:
                    options.append((plan["seconds"], g, plan))
            _, buddy, plan = min(options, default=(None, None, None))
            # Outcomes are display-only, never a condition of selection.
            duel = next(
                (
                    k
                    for k in kills
                    if t - 30 <= k["t"] <= t + 3000 and {k["victim"], k["who"]} == {lead, enemy}
                ),
                None,
            )
            end = min(duration, t + 3000)
            outcome = "No confirmed kill between these two in the observed window."
            if duel and duel["who"] == lead:
                outcome = "You won this duel."
                end = duel["t"]
            elif duel:
                death = duel["t"]
                follow = next(
                    (
                        k
                        for k in kills
                        if death < k["t"] <= death + 3000
                        and k["victim"] == enemy
                        and k["who"] in allies
                    ),
                    None,
                )
                end = min(duration, death + 3000)
                outcome = "You died. " + (
                    "Round ended before a full 3 s trade window."
                    if end < death + 3000
                    else "No trade within 3 s."
                )
                if follow:
                    end = follow["t"]
                    outcome = f"You died. {players[follow['who']]['name']} traded in {(end - death) / 1000:.2f} s."
            yield dict(
                lead=lead,
                enemy=enemy,
                buddy=buddy,
                plan=plan,
                contact=t,
                outcome=outcome,
                end=max(t, end),
                allies=len(allies),
            )
