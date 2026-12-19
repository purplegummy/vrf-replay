"""Synthetic adapter checks only."""

import json
from io import BytesIO

import numpy as np
import pytest

pytest.importorskip("pyarrow")
from tools.audit_replay import FIELDS, compare, timing, unique_indices


def samples():
    cols = {k: np.zeros(4) for k in FIELDS}
    cols.update(
        character_net_guid=np.ones(4, dtype=int),
        time_ms=np.array([2, 2, 10, 210], dtype="uint32"),
        timestamp=np.array([10, 11, 12, 0], dtype="uint32"),
    )
    return cols


def test_batched_samples_gap_and_no_future_plant_match():
    cols = samples()
    cols["pos_x"][-1] = 100
    report = timing(
        cols, [dict(plant_ms=t, plant_x=0, plant_y=0, planter_guid=1) for t in (10, 209)]
    )
    assert report["same_ms"] == report["gaps_over_100ms"] == 1
    assert report["short_step_hz"] == 125
    assert report["plants_with_recent_xy"] == 1
    assert report["max_plant_xy_error"] == 0


def test_ambiguous_keys_excluded():
    assert unique_indices(np.array([5, 5, 1])).tolist() == [2]


def test_compare_tracks_ticks_and_wraps_angles():
    zero = dict(x=0, y=0, z=0)
    path = BytesIO(
        "\n".join(
            json.dumps(
                dict(
                    shooter_character_net_guid=g,
                    time_ms=2,
                    timestamp=11,
                    yaw=360,
                    pitch=0,
                    position=zero,
                    velocity=zero,
                )
            )
            for g in [1, 42]
        ).encode()
    )
    cols = samples()
    cols["pos_x"][0] = 100
    report = compare(cols, path, {1})
    assert report["paired"] == report["csharp_rows"] == report["extra_at_matched_body_ms"] == 1
    assert report["position_within_0.01"] == report["angles_within_0.01"] == 1
