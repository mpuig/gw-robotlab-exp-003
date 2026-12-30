"""Fixed three-start EXP-003 development pilot. No archive or viewer required."""

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

import mujoco as mj
import numpy as np

from src.robot_lab.config import DEFAULT, load
from src.robot_lab.controller import Observation, Scripted
from src.robot_lab.runner import Episode
from src.robot_lab.simulation import MASK

ROOT = Path(__file__).resolve().parent
STARTS = ("S030", "S071", "S072")
TICKS = np.arange(4001)
COMMAND_TICKS = TICKS[:-1:5]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidate_commands(config):
    policy = Scripted(config, "nominal")
    for i in range(1, 5):
        x, *rest = policy.points[i]
        policy.points[i] = (x + 0.001, *rest)
    policy.reset()
    # Scripted is open loop: only tick and phase enter the interpolation.
    return np.array(
        [
            policy.act(Observation(k, (), (), policy.schedule.phase(k))).targets_m
            for k in COMMAND_TICKS.tolist()
        ]
    )


def check_intervention(commands, baseline):
    np.testing.assert_array_equal(commands[:, 1:], baseline[:, 1:])
    u = np.clip(np.minimum(COMMAND_TICKS / 200, (1800 - COMMAND_TICKS) / 600), 0, 1)
    expected = 0.001 * u**2 * (3 - 2 * u)
    np.testing.assert_allclose(commands[:, 0] - baseline[:, 0], expected, atol=1e-18, rtol=0)


def check_trace(trace, state):
    np.testing.assert_array_equal(trace["ticks"], TICKS)
    np.testing.assert_array_equal(trace["action_ticks"], COMMAND_TICKS)
    if trace["actions"].shape != (800, 5) or trace["states"].shape != (4001, len(state)):
        raise ValueError("incomplete trace")
    np.testing.assert_array_equal(trace["states"][0], state)
    for key in ("states", "actions", "block_pos", "block_quat", "tcp", "opening"):
        if not np.isfinite(trace[key]).all():
            raise ValueError(f"nonfinite {key}")


def verify_nominal(ep, ref, record, config):
    np.testing.assert_array_equal(ep.trace["actions"], ref["actions"])
    # Same metric as EXP-001 replay.errors; antipodal quaternions are equivalent.
    distances = np.linalg.norm(ep.trace["block_pos"] - ref["block_pos"], axis=1)
    dots = np.abs((ep.trace["block_quat"] * ref["block_quat"]).sum(axis=1))
    angles = 2 * np.arccos(np.clip(dots, 0, 1))
    if not (
        distances.max() <= config["replay_position_m"]
        and angles.max() <= config["replay_angle_rad"]
    ):
        raise ValueError("block pose outside replay tolerance")
    errors = []
    for event, (kind, tick) in zip(ep.events, record["events"], strict=True):
        if event["type"] != kind or abs(event["tick"] - tick) > 1:
            raise ValueError("event mismatch")
        errors.append(abs(event["tick"] - tick))
    for key in ("M", "D", "classification"):
        if ep.result[key] != record["nominal"][key]:
            raise ValueError(f"outcome mismatch: {key}")
    return {
        "verified": True,
        "max_position_m": float(distances.max()),
        "max_angle_rad": float(angles.max()),
        "max_event_ticks": max(errors),
    }


def run_start(sid, record, config, model):
    path = ROOT / "fixtures" / f"{sid}.npz"
    if sha(path) != record["fixture_sha256"]:
        raise ValueError(f"fixture hash mismatch: {sid}")
    with np.load(path) as data:
        ref = dict(data)
    state = ref["state"]
    if ref["mask"] != MASK or state.shape != (mj.mj_stateSize(model, MASK),):
        raise ValueError("invalid integration state")
    np.testing.assert_array_equal(ref["ticks"], TICKS)
    np.testing.assert_array_equal(ref["action_ticks"], COMMAND_TICKS)
    offset = record["nominal"]["offset_mm"]
    output = {"offset_mm": offset, "state_sha256": hashlib.sha256(state.tobytes()).hexdigest()}
    for arm in ("REPLAY", "BASELINE", "CANDIDATE"):
        commands = None
        if arm == "REPLAY":
            commands = ref["actions"]
        elif arm == "CANDIDATE":
            commands = candidate_commands(config)
        ep = Episode(model, config, state.copy(), "nominal", sid, offset, actions=commands)
        result = ep.run()
        check_trace(ep.trace, state)
        row = {key: result[key] for key in ("M", "D", "classification", "motion_s", "delivery_s")}
        if arm == "CANDIDATE":
            # BASELINE has already matched every archived command exactly.
            check_intervention(ep.trace["actions"], ref["actions"])
        else:
            row["archive_check"] = verify_nominal(ep, ref, record, config)
        for key in ("actions", "states"):
            row[f"{key}_sha256"] = hashlib.sha256(ep.trace[key].tobytes()).hexdigest()
        row["trace_verified"] = True
        output[arm] = row
    return output


def run(output_path):
    pins = json.loads((ROOT / "fixtures/pins.json").read_text())
    for rel, digest in pins["upstream_sha256"].items():
        if sha(ROOT / rel) != digest:
            raise ValueError(f"changed upstream file: {rel}")
    if mj.__version__ != pins["archive_metadata"]["versions"]["mujoco"]:
        raise ValueError("MuJoCo version mismatch")
    config, model = load(DEFAULT)
    return {
        "scope": "EXP-003 DEVELOPMENT only",
        "started_utc": datetime.now(UTC).isoformat(),
        "system": platform.platform(),
        "python": platform.python_version(),
        "mujoco": mj.__version__,
        "numpy": np.__version__,
        "command": "uv run --frozen python pilot.py " + output_path,
        "sha256": {
            name: sha(ROOT / name)
            for name in (
                "PROTOCOL.md",
                "fixtures/pins.json",
                "pilot.py",
                "extract.py",
                "pyproject.toml",
                "uv.lock",
            )
        },
        "checks": {
            "states_per_episode": len(TICKS),
            "commands_per_episode": len(COMMAND_TICKS),
            "position_tolerance_m": config["replay_position_m"],
            "angle_tolerance_rad": config["replay_angle_rad"],
            "event_tolerance_ticks": 1,
        },
        "starts": {sid: run_start(sid, pins["starts"][sid], config, model) for sid in STARTS},
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: uv run --frozen python pilot.py NEW_RESULT.json")
    with Path(sys.argv[1]).open("x") as out:
        out.write(json.dumps(run(sys.argv[1]), indent=2, allow_nan=False) + "\n")
