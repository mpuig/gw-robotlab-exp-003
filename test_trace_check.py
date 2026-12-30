"""Exercise the independent trace check using only the three recorded pilot starts."""

import json
from copy import deepcopy

import numpy as np
import pytest

from pilot import DEFAULT, ROOT, STARTS, Episode, candidate_commands, load
from trace_check import audit


def _episode(sid, arm):
    config, model = load(DEFAULT)
    offset = json.loads((ROOT / "results.json").read_text())["starts"][sid]["offset_mm"]
    with np.load(ROOT / "fixtures" / f"{sid}.npz") as fixture:
        initial = fixture["state"]
        commands = fixture["actions"] if arm == "REPLAY" else None
    if arm == "CANDIDATE":
        commands = candidate_commands(config)
    episode = Episode(model, config, initial.copy(), "nominal", sid, offset, commands)
    episode.run()
    return episode.trace, episode.result, episode.events, initial


@pytest.mark.parametrize("sid", STARTS)
@pytest.mark.parametrize("arm", ["REPLAY", "BASELINE", "CANDIDATE"])
def test_audit_pilot(sid, arm):
    assert audit(*_episode(sid, arm)) is None


@pytest.fixture(scope="module")
def baseline():
    return _episode("S030", "BASELINE")


def test_antipodal_quaternions(baseline):
    trace, result, events, initial = baseline
    audit(dict(trace, block_quat=-trace["block_quat"]), result, events, initial)


@pytest.mark.parametrize(
    "field,index,value,reason",
    [
        ("ticks", 2317, 2316, "ticks"),
        ("action_ticks", -1, 4000, "action_ticks"),
        ("phase", 3000, "return", "phase"),
        ("states", (0, 25), 1, "initial state"),
        ("states", (2573, 0), 6, "clock"),
        ("states", (4000, 35), 1, "ctrl"),
        ("states", (2047, 27), np.nan, "nonfinite"),
        ("states", (3058, 17), 0.011, "events"),
        ("actions", (100, 0), 0.001, "ctrl"),
        ("tcp", (401, 2), 0, "tcp"),
        ("opening", 3156, 0, "opening"),
        ("block_pos", (301, 1), 0, "block_pos"),
        ("block_quat", (1023, 0), 2, "block_quat"),
        ("inside", 2122, True, "inside"),
        ("bilateral", 804, False, "bilateral"),
    ],
)
def test_reject_corrupt_sample(baseline, field, index, value, reason):
    trace, result, events, initial = deepcopy(baseline)
    trace[field][index] = value
    with pytest.raises(ValueError, match=reason):
        audit(trace, result, events, initial)


@pytest.mark.parametrize("field", ["states", "actions", "inside", "block_quat"])
def test_reject_incomplete_trace(baseline, field):
    trace, result, events, initial = baseline
    with pytest.raises(ValueError):
        audit({**trace, field: trace[field][:-1]}, result, events, initial)


def test_reject_inside_claim_when_block_protrudes(baseline):
    trace, result, events, initial = deepcopy(baseline)
    # The center remains inside, but the block extends beyond the east wall.
    trace["states"][3001, 6] = trace["block_pos"][3001, 0] = 0.055
    with pytest.raises(ValueError, match="inside"):
        audit(trace, result, events, initial)


def test_reject_inconsistent_event_time(baseline):
    trace, result, events, initial = deepcopy(baseline)
    events[-1]["time_s"] -= 0.002
    with pytest.raises(ValueError, match="events"):
        audit(trace, result, events, initial)


def test_reject_missing_transient_exit(baseline):
    trace, result, events, initial = baseline
    with pytest.raises(ValueError, match="events"):
        audit(trace, result, [e for e in events if e["type"] != "exit"], initial)


@pytest.mark.parametrize(
    "field,value",
    [
        ("M", False),
        ("D", False),
        ("motion_s", None),
        ("delivery_s", 5.264),
        ("classification", "completed_missed"),
        ("delivery_timeout", True),
        ("inside_at_deadline", False),
        ("exited_after_verification", True),
        ("valid", False),
        ("max_tracking_m", {}),
        ("max_penetration_m", 0.0),
    ],
)
def test_reject_inconsistent_result(baseline, field, value):
    trace, result, events, initial = baseline
    with pytest.raises(ValueError, match=field):
        audit(trace, {**result, field: value}, events, initial)
