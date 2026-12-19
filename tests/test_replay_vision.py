"""Synthetic visibility evidence tests."""

import pytest

pytest.importorskip("pyarrow")
from tools.replay_vision import ability_intel, intervals


def test_overrides_preserve_unmodified_entries_and_clear():
    def update(time, size, changes):
        for k, v in changes.items():
            yield dict(
                actor_net_guid=1,
                field_name=f"VisibleCharacterOverrides[{k}].VisibleCharacterOverrides",
                value_i64=v,
            )
        yield dict(
            actor_net_guid=1,
            field_name="VisibleCharacterOverrides",
            raw_bits=bytes([2 * size, 0]),
            time_ms=time,
        )

    rows = [
        *update(100, 1, {0: 2}),
        *update(200, 2, {1: 3}),
        *update(300, 1, {0: 3}),
        *update(400, 0, {}),
    ]
    assert list(intervals(rows, {1: "A", 2: "B", 3: "B"})) == [(1, 2, 100, 300), (1, 3, 200, 400)]
    assert not list(intervals(rows[:2], {1: "A", 2: "B"}))


def test_report_time_not_applied_to_all_targets_or_precast():
    cast = dict(
        player_uuid="a",
        round=0,
        round_phase=4,
        cast_time=1,
        slot=5,
        effects=[
            dict(
                localized_stat="EnemiesRevealed",
                time=1.5,
                affected_targets=[dict(subject="b"), dict(subject="c")],
            )
        ],
    )

    def get():
        return ability_intel(
            [cast],
            dict(a=1, b=2, c=3),
            {1: dict(side="A"), 2: dict(side="B"), 3: dict(side="B")},
            dict(buy_end_ms=10000, post_round_ms=20000, round_number=0),
            [(1, 2, 11500, 12000), (1, 3, 11950, 12450)],
        )

    result = get()
    assert [o["start"] for o in result["overrides"]] == [1500, 1950]
    assert all(o["caster"] == 1 for o in result["overrides"])
    cast["cast_time"] = 4
    assert not get()["effects"]
    assert not get()["overrides"][0]["caster"]
