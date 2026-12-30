import json
from types import SimpleNamespace

import numpy as np
import pytest

from pilot import DEFAULT, ROOT, candidate_commands, check_intervention, run, sha, verify_nominal
from src.robot_lab.config import read


def test_three_development_pairs():
    saved = json.loads((ROOT / "results.json").read_text())
    for name, digest in saved["sha256"].items():
        assert sha(ROOT / name) == digest
    starts = run("regression.json")["starts"]
    assert list(starts) == ["S030", "S071", "S072"]
    for sid, pair in starts.items():
        assert pair["state_sha256"] == saved["starts"][sid]["state_sha256"]
        assert pair["REPLAY"] == pair["BASELINE"]
        assert pair["REPLAY"]["archive_check"]["verified"]
        for arm in ("BASELINE", "CANDIDATE"):
            assert pair[arm]["trace_verified"]
            for key in ("actions_sha256", "M", "D", "classification"):
                assert pair[arm][key] == saved["starts"][sid][arm][key]


def test_candidate_waypoints_and_return():
    with np.load(ROOT / "fixtures/S030.npz") as data:
        baseline = data["actions"]
    commands = candidate_commands(read(DEFAULT))
    np.testing.assert_array_equal(commands[:, 1:], baseline[:, 1:])
    x = commands[:, 0]
    assert x[0] == 0 and x[20] == 0.0005
    assert np.all(x[40:241] == 0.001)
    assert x[300] == 0.0005 and np.all(x[360:] == 0)
    commands[400, 0] = 0.001
    with pytest.raises(AssertionError):
        check_intervention(commands, baseline)


def test_replay_tolerance_and_rejection():
    config = read(DEFAULT)
    record = json.loads((ROOT / "fixtures/pins.json").read_text())["starts"]["S030"]
    with np.load(ROOT / "fixtures/S030.npz") as data:
        ref = dict(data)
    trace = dict(ref, block_quat=-ref["block_quat"], block_pos=ref["block_pos"].copy())
    events = [{"type": kind, "tick": tick} for kind, tick in record["events"]]
    ep = SimpleNamespace(trace=trace, events=events, result=record["nominal"].copy())
    events[1]["tick"] += 1
    assert verify_nominal(ep, ref, record, config)["max_event_ticks"] == 1
    events[1]["tick"] += 1
    with pytest.raises(ValueError, match="event mismatch"):
        verify_nominal(ep, ref, record, config)
    events[1]["tick"] -= 2
    trace["block_pos"][123, 0] += 1.1e-5
    with pytest.raises(ValueError, match="block pose"):
        verify_nominal(ep, ref, record, config)
    trace["block_pos"] = ref["block_pos"]
    ep.result["D"] = False
    with pytest.raises(ValueError, match="outcome mismatch"):
        verify_nominal(ep, ref, record, config)
