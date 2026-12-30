"""Post-pilot audit of the pinned scene, independent of the online outcome checks."""

import hashlib
import json

import numpy as np
import pytest

from pilot import DEFAULT, ROOT, STARTS, Episode, candidate_commands, load


def first_window(ok, intervals):
    # The endpoints are samples too. 500 intervals need 501 consecutive states.
    if len(ok) <= intervals:
        return None
    windows = np.lib.stride_tricks.sliding_window_view(ok, intervals + 1)
    hits = np.flatnonzero(windows.all(axis=1))
    return (int(hits[0]) + intervals) / 500 if hits.size else None


def test_dwell_boundary():
    assert first_window(np.ones(500, dtype=bool), 500) is None
    assert first_window(np.ones(501, dtype=bool), 500) == 1
    assert first_window(np.arange(1001) != 499, 500) == 2


def in_bin(qpos):
    # Free joint at the block center. Project the rotated half-extents onto
    # the three world axes rather than enumerating corners as the judge does.
    w, x, y, z = qpos[:, 8:12].T
    rotation = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    ).transpose(2, 0, 1)
    radius = np.abs(rotation) @ [0.012, 0.015, 0.015]
    separation = np.abs(qpos[:, 5:8] - [0, 0.120, 0.035])
    return np.all(separation + radius <= [0.0601, 0.0501, 0.0301], axis=1)


@pytest.mark.parametrize("sid", STARTS)
def test_recorded_outcomes_from_raw_states(sid):
    row = json.loads((ROOT / "results.json").read_text())["starts"][sid]
    config, model = load(DEFAULT)
    assert model.nq == 12 and model.nv == 11
    with np.load(ROOT / "fixtures" / f"{sid}.npz") as f:
        state, replay = f["state"], f["actions"]
    phases = [
        "prepare",
        "descend",
        "close",
        "lift",
        "transfer",
        "lower",
        "release",
        "retract",
        "return",
        "hold",
    ]
    boundaries = [0, 200, 600, 800, 1200, 1800, 2000, 2200, 2400, 3000, 4001]
    for arm, commands in [
        ("REPLAY", replay),
        ("BASELINE", None),
        ("CANDIDATE", candidate_commands(config)),
    ]:
        episode = Episode(model, config, state.copy(), "nominal", sid, row["offset_mm"], commands)
        episode.run()
        trace = episode.trace
        saved = row[arm]
        for key in ("states", "actions"):
            assert hashlib.sha256(trace[key].tobytes()).hexdigest() == saved[key + "_sha256"]
        raw = trace["states"]
        np.testing.assert_array_equal(raw[0], state)
        np.testing.assert_allclose(raw[:, 0] - raw[0, 0], np.arange(4001) / 500, rtol=0, atol=1e-10)
        np.testing.assert_array_equal(trace["phase"], np.repeat(phases, np.diff(boundaries)))
        # mjSTATE_INTEGRATION: time, qpos (Y, X, Z, fingers, free joint), qvel, ...
        q = raw[:, 1:13]
        inside = in_bin(q)
        np.testing.assert_array_equal(inside, trace["inside"])
        parked = (
            (np.arange(4001) >= 3000)
            & (np.abs(q[:, :3] - [-0.120, 0, 0.140]).max(axis=1) <= 0.002)
            & (np.abs(q[:, 3] + q[:, 4] - 0.040) <= 0.001)
            & (np.abs(raw[:, 13:18]).max(axis=1) <= 0.010)
        )
        for mask, ticks, flag, key in [
            (inside, 500, "D", "delivery_s"),
            (parked, 50, "M", "motion_s"),
        ]:
            verified = first_window(mask, ticks)
            assert verified == saved[key]
            assert (verified is not None) == saved[flag]
