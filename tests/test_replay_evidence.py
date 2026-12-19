"""Synthetic regression checks. No replay files required."""

import pytest

pytest.importorskip("pyarrow")
from tools.replay_evidence import life_records, packed_ref, teams


def test_packed_reference_is_exact():
    assert packed_ref(bytes.fromhex("6904"), 16) == 308
    assert packed_ref(bytes.fromhex("6904"), 15) is None
    assert packed_ref(bytes.fromhex("6804"), 16) is None
    assert packed_ref(bytes.fromhex("69"), 8) is None


def test_team_graph_rejects_missing_links():
    players = [dict(actor_net_guid=i, character_net_guid=i + 100) for i in range(10)]

    def field(actor, kind, ref):
        return dict(
            actor_net_guid=actor,
            field_name=kind,
            bit_count=8,
            raw_bits=bytes([ref * 2]),
            group_path="test."
            + ("BaseTeamState" if kind == "TeamComponent" else "BombPlayerState_C"),
        )

    fields = [field(i, "AssignedTeamState", 11 + i % 2) for i in range(10)]
    fields.extend([field(11, "TeamComponent", 20), field(12, "TeamComponent", 21)])
    net = {20: dict(path="RedTeam"), 21: dict(path="BlueTeam")}
    assert teams(players, fields, net)[101] == "Blue"
    assert not teams(players, fields[1:], net)
    assert not teams(players, [*fields, field(0, "AssignedTeamState", 12)], net)


def test_never_subtract_or_treat_all_attachments_as_armor():
    data = dict(
        identity=dict(actor_net_guid=9, time_ms=100),
        route="damage",
        section_state=dict(
            eligible_for_state_comparison=True,
            sections=[
                dict(
                    changed_component_path="HealthDamageSection",
                    changed_component_ref=7,
                    life_result=43,
                    delta_life=-5,
                ),
                dict(
                    changed_component_path="AttachedDamageSection",
                    changed_component_ref=8,
                    life_result=4,
                ),
            ],
        ),
    )
    net = {8: dict(outer_net_guid=13)}
    rows = list(life_records([data], {9}, net, {}))
    assert [(x["kind"], x["value"]) for x in rows] == [("hp", 43)]
    assert list(life_records([data], {9}, net, {13: "LightArmorItem_C"}))[1]["kind"] == "armor"
    data["section_state"]["eligible_for_state_comparison"] = False
    assert not list(life_records([data], {9}, net, {}))
