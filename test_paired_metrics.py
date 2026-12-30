"""In-memory outcome records only. No scene, case files, or simulation."""

import pytest

from paired_metrics import REQUIRED_SUITES, strict_gate, summarize


def arm(delivery, motion):
    return {
        "D": delivery is not None,
        "M": motion is not None,
        "delivery_s": delivery,
        "motion_s": motion,
        "trace_verified": True,
    }


def pair(baseline, candidate):
    return {"offset_mm": 0, "BASELINE": baseline, "CANDIDATE": candidate}


def verified_pair():
    baseline = arm(None, 6)
    baseline.update(archive_check={"verified": True}, classification="completed_missed")
    return {**pair(baseline, arm(5, 6)), "REPLAY": baseline.copy()}


def test_transitions_rates_and_independent_paired_times():
    rows = {
        "a": pair(arm(5, 6), arm(4.5, 6.25)),
        "b": pair(arm(None, None), arm(8, None)),
        "c": pair(arm(5, None), arm(None, 6)),
        "d": pair(arm(None, 6), arm(None, 6)),
        "e": pair(arm(None, 6), arm(5, None)),
    }
    report = summarize("local", rows, rows)
    assert report["valid_pairs"] == report["expected_pairs"] == 5
    assert report["invalid_count"] == 0
    delivery = report["delivery"]
    assert delivery["counts"] == {"both": 1, "fixed": 2, "regressed": 1, "neither": 1}
    assert delivery["baseline_count"] == 2
    assert delivery["candidate_count"] == 3
    assert delivery["baseline_rate"] == 2 / 5
    assert delivery["candidate_rate"] == 3 / 5
    assert delivery["net_change"] == 1 / 5
    assert delivery["paired_differences_s"] == {"a": -0.5}
    motion = report["motion"]
    assert motion["counts"] == {"both": 2, "fixed": 1, "regressed": 1, "neither": 1}
    assert motion["transitions"]["e"] == "regressed"
    assert motion["paired_differences_s"] == {"a": 0.25, "d": 0}


def test_invalid_and_missing_pairs_are_not_misses_or_denominators():
    rows = {
        "loss": pair(arm(4, 6), arm(None, 6)),
        "fault": {"invalid_reason": "numerical fault"},
        "partial": {"offset_mm": 0, "BASELINE": arm(None, None)},
    }
    report = summarize("held_out", [*rows, "missing"], rows)
    assert report["expected_pairs"] == 4
    assert report["valid_pairs"] == 1
    assert report["invalid_count"] == 3
    assert report["invalid_pairs"] == {
        "fault": "numerical fault",
        "partial": "CANDIDATE: missing or malformed arm",
        "missing": "missing or malformed pair",
    }
    assert report["delivery"]["net_change"] == -1
    assert report["delivery"]["counts"]["neither"] == 0
    assert report["motion"]["paired_differences_s"] == {"loss": 0}


@pytest.mark.parametrize(
    "change",
    [
        {"trace_verified": False},
        {"trace_verified": 1},
        {"invalid_reason": "incomplete trace"},
        {"D": 1},
        {"M": False},
        {"delivery_s": None},
        {"delivery_s": float("nan")},
        {"motion_s": float("inf")},
        {"motion_s": True},
        {"motion_s": -1},
        {"motion_s": 8.001},
    ],
)
def test_invalid_arm_blocks_both_endpoints_and_zero_denominator_is_undefined(change):
    row = pair(arm(5, 6), {**arm(5, 6), **change})
    report = summarize("local", ["id"], {"id": row})
    assert report["invalid_pairs"]["id"].startswith("CANDIDATE:")
    assert report["valid_pairs"] == 0
    for endpoint in ("motion", "delivery"):
        stats = report[endpoint]
        assert sum(stats["counts"].values()) == 0
        assert stats["baseline_rate"] is stats["candidate_rate"] is stats["net_change"] is None
        assert not stats["paired_differences_s"]


@pytest.mark.parametrize("name", ["REPLAY", "BASELINE"])
def test_known_requires_both_archive_checks(name):
    row = verified_pair()
    row[name]["archive_check"] = {"verified": False}
    report = summarize("known", ["id"], {"id": row})
    assert name in report["invalid_pairs"]["id"]


def test_replay_is_only_a_check_and_mismatch_is_not_a_fix():
    row = verified_pair()
    row["REPLAY"].update(D=True, delivery_s=5)
    report = summarize("known", ["id"], {"id": row})
    assert "mismatch" in report["invalid_pairs"]["id"]
    assert report["delivery"]["counts"]["fixed"] == 0


def test_two_null_classifications_do_not_verify_replay():
    row = verified_pair()
    row["BASELINE"]["classification"] = row["REPLAY"]["classification"] = None
    report = summarize("known", ["id"], {"id": row})
    assert "classification" in report["invalid_pairs"]["id"]


def test_suite_roster_errors():
    with pytest.raises(ValueError, match="duplicate"):
        summarize("local", ["a", "a"], {})
    with pytest.raises(ValueError, match="unexpected"):
        summarize("local", [], {"a": {}})
    with pytest.raises(ValueError, match="mislabeled"):
        strict_gate({"known": summarize("local", [], {})})


def test_gate_requires_all_suites_but_only_one_delivery_fix_overall():
    reports = {
        name: summarize(name, ["id"], {"id": pair(arm(5, 6), arm(5, 6))})
        for name in REQUIRED_SUITES
        if name != "known"
    }
    assert not strict_gate(reports)["passes"]
    reports["known"] = summarize("known", ["id"], {"id": verified_pair()})
    assert strict_gate(reports) == {"passes": True, "blockers": []}
    reports["local"] = summarize("local", [], {})
    assert not strict_gate(reports)["passes"]


@pytest.mark.parametrize(
    ("candidate", "blocker"),
    [
        (arm(None, 6), "delivery regression"),
        (arm(5, None), "motion regression"),
        ({"invalid_reason": "numerical fault"}, "invalid pairs"),
    ],
)
def test_gate_rejects_each_loss_or_invalid_even_with_fixes(candidate, blocker):
    reports = {name: summarize(name, ["fix"], {"fix": verified_pair()}) for name in REQUIRED_SUITES}
    reports["local"] = summarize("local", ["id"], {"id": pair(arm(5, 6), candidate)})
    gate = strict_gate(reports)
    assert not gate["passes"]
    assert len(gate["blockers"]) == 1 and blocker in gate["blockers"][0]


def test_gate_requires_delivery_fix_not_just_motion_gain():
    row = verified_pair()
    row["CANDIDATE"] = arm(None, 6)
    reports = {name: summarize(name, ["id"], {"id": row}) for name in REQUIRED_SUITES}
    reports["local"] = summarize("local", ["id"], {"id": pair(arm(None, None), arm(None, 6))})
    assert strict_gate(reports) == {"passes": False, "blockers": ["no delivery fix"]}
