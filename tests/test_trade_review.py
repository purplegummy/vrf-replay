"""Synthetic spacing examples with no assumptions about line of sight."""

import pytest

from tools.trade_review import trade_reviews


def fixture():
    def player(xs):
        return dict(
            side="atk",
            dead=[],
            points=list(zip([1000, 2000, 3500, 4999], xs, [0] * 4, strict=True)),
        )

    players = {1: player([1, 3, 9, 15]), 2: player([0, 1, 2, 3]), 3: dict(side="def")}
    players[1]["dead"] = [[5100, 12001]]
    events = [dict(kind="kill", t=5100, who=3, victim=1)]
    hits = [
        dict(t=5000, body=1, source=3, killed=False),
        dict(t=5108, body=1, source=3, killed=True, held_matches=True),
    ]
    return players, events, hits


def test_question_uses_pre_hit_distance():
    (result,) = trade_reviews(*fixture(), 12000)
    assert result == dict(lead=1, buddy=2, prior=2, gap=12, contact=5000, death=5100, trade=None)


def test_return_kill_can_end_round_early():
    p, e, h = fixture()
    e.append(dict(kind="kill", who=2, victim=3, t=7200))
    assert next(trade_reviews(p, e, h, 7210))["trade"] == 2100
    e[-1]["victim"] = 4
    assert not list(trade_reviews(p, e, h, 7210))


@pytest.mark.parametrize(
    "reason", ["plant", "cast", "support", "busy", "hit", "gap", "solo", "retreat", "unknown"]
)
def test_avoid_unjustified_reviews(reason):
    p, e, h = fixture()
    if reason == "plant":
        e.append(dict(kind="spike", t=2000))
    if reason == "cast":
        e.append(dict(kind="cast", who=1, t=3100))
    if reason == "support":
        p[4] = dict(side="atk", points=p[1]["points"], dead=[])
    if reason == "busy":
        h.append(dict(body=2, source=4, t=5020, killed=False))
    if reason == "hit":
        h.append(dict(body=3, source=2, t=6400, killed=False))
    if reason == "gap":
        p[2]["points"].pop()
    if reason == "solo":
        p[2]["dead"] = [[750, 9000]]
    if reason == "retreat":
        p[2]["points"][-1] = (4999, -7, 0)
    if reason == "unknown":
        h[1]["held_matches"] = None
    assert not list(trade_reviews(p, e, h, 12000))
