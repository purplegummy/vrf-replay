"""Synthetic display projection and timing checks."""

import pytest

pytest.importorskip("pyarrow")
import pyarrow as pa

from tools.build_round_replay import life_windows, project, track

LEVEL = dict(xMultiplier=0.01, yMultiplier=-0.01, xScalarToAdd=0.5, yScalarToAdd=0.5)


def test_revive_requires_observed_reset_between_deaths():
    assert life_windows([200, 950], [[208, 0], [500, 100], [958, 0]], 1000) == [
        [200, 500],
        [950, 1001],
    ]
    assert life_windows([], [], 1000) == []
    with pytest.raises(ValueError, match="reset"):
        life_windows([200, 950], [[208, 0], [958, 0]], 1000)


def test_rotated_axes_follow_yaw():
    assert project(LEVEL, 10, 0) == [0.6, 0.5]
    assert project(LEVEL, 0, 10) == [0.5, 0.6]


def test_same_time_retains_last_sample_and_rejects_missing_life():
    rows = pa.table(
        dict(
            time_ms=[0, 0, 10],
            character_net_guid=[1, 1, 1],
            pos_x=[0, 10, 11],
            pos_y=[0, 0, 0],
            yaw=[0, 359, 1],
            pitch=[0, 359, 0],
        )
    )
    assert track(rows, 1, 0, 10, LEVEL) == [[0, 0.6, 0.5, 359, -1], [10, 0.61, 0.5, 1, 0]]
    with pytest.raises(ValueError, match="Incomplete"):
        track(rows, 1, 0, 200, LEVEL)
