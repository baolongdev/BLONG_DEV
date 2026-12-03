"""Pure protocol tests for the dashboard's self-contained RH56DFQ driver."""

from drivers import inspire_hand


def test_rh56dfq_has_stable_two_hand_motor_layout():
    assert inspire_hand.RIGHT_HAND_IDS == list(range(6))
    assert inspire_hand.LEFT_HAND_IDS == list(range(6, 12))
    assert len(inspire_hand.FINGER_NAMES) == 6
    assert len(inspire_hand.ALL_HAND_IDS) == 12


def test_full_open_preset_targets_all_twelve_motors():
    values = inspire_hand.POSE_PRESETS["open_full"]
    assert values == [0.0] * 6

    targets = {
        motor_id: values[index]
        for hand_ids in (inspire_hand.RIGHT_HAND_IDS, inspire_hand.LEFT_HAND_IDS)
        for index, motor_id in enumerate(hand_ids)
    }
    assert list(targets) == list(range(12))
    assert list(targets.values()) == [0.0] * 12


def test_raw_state_and_dashboard_state_are_distinct():
    # The driver deliberately exposes both values so a hardware q convention
    # issue cannot be mistaken for a missing DDS state stream.
    assert inspire_hand._from_hw(0, 0.0) == 1.0
    assert inspire_hand._to_hw(0, 0.0) == 1.0
