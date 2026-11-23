from benchmark.recovery import first, summarise


def test_first_returns_the_first_matching_item_or_none():
    assert first([1, 2, 3, 4], lambda x: x > 2) == 3
    assert first([1, 2], lambda x: x > 2) is None


def test_summarise_skips_missing_values():
    runs = [
        {"time_to_recovery_s": 1.0, "detection_s": 0.9, "repair_s": 0.03, "deploy_gap_s": 0.5, "failed_after_deploy": 10},
        {"time_to_recovery_s": 3.0, "detection_s": None, "repair_s": None, "deploy_gap_s": 0.7, "failed_after_deploy": 30},
    ]
    rows = {row[0]: row[1:] for row in summarise(runs)}
    assert rows["time_to_recovery_s"] == (2.0, 2.0, 1.0, 3.0)
    assert rows["detection_s"] == (0.9, 0.9, 0.9, 0.9)
