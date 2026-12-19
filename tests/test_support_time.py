from tools.support_time import Radar, support_reviews


def test_angle_beats_distance():
    radar = Radar([[0, 50, 51, 100] if i < 60 else [0, 100] for i in range(100)], 20)
    target = (0.6, 0.5)
    assert radar.support((0.45, 0.5, 0), target, [])["seconds"] > 0
    assert radar.support((0.6, 0.99, -90), target, [])["seconds"] == 0
    assert radar.support((0.6, 0.99, -90), target, [(60, 50)]) is None


def test_both_sides_and_fatal_clock_offset():
    players = {
        i: dict(side=i % 2, dead=[[1000, 5000]] if i == 1 else [], points=[[990, i / 5, 0.5, 0]])
        for i in range(1, 5)
    }
    hit = dict(
        source=2, body=1, t=1016, killed=True, held_matches=True, weapon="Vandal", wallbang=False
    )
    kill = dict(kind="kill", t=1000, who=2, victim=1)
    rows = list(support_reviews(players, [kill], [hit, hit], 5000, Radar([[0, 100]] * 100, 20), []))
    assert [(r["lead"], r["buddy"], r["contact"]) for r in rows] == [(1, 3, 1000), (2, 4, 1000)]
