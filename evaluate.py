"""EXP-003 v1: lock inputs, sample once, execute paired runs and audit saved traces."""

import argparse
import hashlib
import json
import platform
import secrets
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import mujoco as mj
import numpy as np

from paired_metrics import REQUIRED_SUITES, strict_gate, summarize
from pilot import (
    DEFAULT,
    ROOT,
    STARTS,
    Episode,
    candidate_commands,
    check_intervention,
    check_trace,
    load,
    sha,
    verify_nominal,
)
from src.robot_lab.controller import Observation, Scripted
from src.robot_lab.simulation import prepare
from suites import build
from trace_check import audit

LOCK = ROOT / "freeze"
ARMS = ("BASELINE", "CANDIDATE")
PINS = json.loads((ROOT / "fixtures/pins.json").read_text())


def now():
    return datetime.now(UTC).isoformat()


def write(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def read(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inputs():
    versions = [platform.python_version(), mj.__version__, np.__version__]
    require(versions == ["3.12.11", "3.17.0", "2.6.0"], "environment mismatch")
    paths = [
        "EVALUATION.md",
        "PROTOCOL.md",
        "evaluate.py",
        "suites.py",
        "trace_check.py",
        "paired_metrics.py",
        "results.json",
        ".python-version",
        "fixtures/exp001-v1.csv",
    ]
    upstream = {**PINS["upstream_sha256"], **read(ROOT / "results.json")["sha256"]}
    for sid in STARTS:
        upstream[f"fixtures/{sid}.npz"] = PINS["starts"][sid]["fixture_sha256"]
    for name, digest in upstream.items():
        require(sha(ROOT / name) == digest, f"changed pilot input: {name}")
    return {"versions": versions, "files": {**upstream, **{p: sha(ROOT / p) for p in paths}}}


def verify_inputs():
    require(inputs() == read(LOCK / "inputs.json")["inputs"], "frozen input mismatch")


def validate(cases):
    require(len({c["id"] for c in cases}) == len(cases) == 433, "incorrect roster size")
    require(
        [c["suite"] for c in cases] == ["known"] * 3 + ["local"] * 30 + ["held_out"] * 400, "order"
    )
    require(tuple(c["id"] for c in cases[:3]) == STARTS, "known starts")
    require(len({round(c["offset_mm"], 9) for c in cases}) == 433, "duplicate position")
    for sid in STARTS:
        group = [c for c in cases[3:33] if c["anchor"] == sid]
        require(
            sorted(c["delta_mm"] for c in group)
            == [-1, -0.5, -0.25, -0.1, -0.05, 0.05, 0.1, 0.25, 0.5, 1],
            "local grid",
        )
        for c in group:
            x = PINS["starts"][sid]["nominal"]["offset_mm"] + c["delta_mm"]
            require(abs(x - c["offset_mm"]) < 1e-10, "wrong perturbation")
    for i, c in enumerate(cases[33:]):
        require((i - 200) / 10 <= c["offset_mm"] < (i - 199) / 10, "wrong stratum")


def sample():
    verify_inputs()
    with (LOCK / "seed.txt").open("x") as f:
        seed = secrets.randbits(64)
        f.write(f"{seed}\n")
    roster = build(seed)
    validate(roster["cases"])
    write(LOCK / "roster.json", roster)
    write(
        LOCK / "seal.json",
        {
            "utc": now(),
            "hashes": {p: sha(LOCK / p) for p in ["inputs.json", "seed.txt", "roster.json"]},
        },
    )


def verify():
    verify_inputs()
    seal = read(LOCK / "seal.json")
    hashes = {p: sha(LOCK / p) for p in ["inputs.json", "seed.txt", "roster.json"]}
    require(seal["hashes"] == hashes, "roster or lock changed")
    roster = read(LOCK / "roster.json")
    require(build(int((LOCK / "seed.txt").read_text())) == roster, "regeneration mismatch")
    validate(roster["cases"])
    return roster["cases"]


def array_hash(a):
    return hashlib.sha256(a.tobytes()).hexdigest()


def order(i):
    return (("REPLAY",) if i < 3 else ()) + (ARMS if i % 2 == 0 else ARMS[::-1])


def reference(sid):
    with np.load(ROOT / "fixtures" / f"{sid}.npz") as f:
        return dict(f)


def baseline_commands(config):
    script = Scripted(config, "nominal")
    script.reset()
    return np.array(
        [
            script.act(Observation(k, (), (), script.schedule.phase(k))).targets_m
            for k in range(0, 4000, 5)
        ]
    )


def first_difference(trace, events, ref, record, config):
    distances = np.linalg.norm(trace["block_pos"] - ref["block_pos"], axis=1)
    angles = 2 * np.arccos(
        np.clip(np.abs((trace["block_quat"] * ref["block_quat"]).sum(axis=1)), 0, 1)
    )
    ticks = list(
        np.flatnonzero(
            (distances > config["replay_position_m"]) | (angles > config["replay_angle_rad"])
        )
    )
    ticks.extend(5 * np.flatnonzero((trace["actions"] != ref["actions"]).any(axis=1)))
    expected = record["events"]
    for e, (kind, k) in zip(events, expected, strict=False):
        if e["type"] != kind or abs(e["tick"] - k) > 1:
            ticks.append(min(e["tick"], k))
    if len(events) > len(expected):
        ticks.append(events[len(expected)]["tick"])
    if len(expected) > len(events):
        ticks.append(expected[len(events)][1])
    return int(min(ticks)) if ticks else None


def measure(root, i, case):
    sid = case["id"]
    path = root / sid
    path.mkdir()
    pair = {**case, "order": list(order(i))}
    try:
        config, model = load(DEFAULT)
        ref = reference(sid) if i < 3 else None
        x = case["offset_mm"]
        state = ref["state"] if ref else prepare(model, x, 250)
        np.save(path / "initial.npy", state)
        pair.update(state_sha256=array_hash(state), settled_mm=float(state[6] * 1000))
        for arm in order(i):
            try:
                start = perf_counter()
                commands = None
                if arm == "REPLAY":
                    commands = ref["actions"]
                elif arm == "CANDIDATE":
                    commands = candidate_commands(config)
                ep = Episode(model, config, state.copy(), "nominal", sid, x, commands)
                result = ep.run()
                elapsed = perf_counter() - start
                file = path / f"{arm}.npz"
                np.savez_compressed(file, **ep.trace)
                row = {
                    **result,
                    "events": ep.events,
                    "wall_s": elapsed,
                    "file_sha256": sha(file),
                    "states_sha256": array_hash(ep.trace["states"]),
                    "actions_sha256": array_hash(ep.trace["actions"]),
                }
                pair[arm] = row
                verify_arm(arm, case, state, ep.trace, row, config, ref, record=True)
            except Exception as exc:  # noqa: BLE001 - preserve failures without retrying an arm
                pair.setdefault(arm, {})["invalid_reason"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001 - account for preparation failures in the roster
        pair["invalid_reason"] = f"{type(exc).__name__}: {exc}"
    write(path / "pair.json", pair)
    return sha(path / "pair.json")


def verify_arm(arm, case, state, trace, row, config, ref, record=False):
    sid = case["id"]
    require(
        row["scenario"] == sid and row["offset_mm"] == case["offset_mm"] and row["valid"],
        "identity",
    )
    check_trace(trace, state)
    for key in ("actions", "states"):
        require(array_hash(trace[key]) == row[key + "_sha256"], key)
    baseline = baseline_commands(config)
    if arm == "CANDIDATE":
        check_intervention(trace["actions"], baseline)
    else:
        np.testing.assert_array_equal(trace["actions"], baseline)
    if ref and arm != "CANDIDATE":
        pin = PINS["starts"][sid]
        tick = first_difference(trace, row["events"], ref, pin, config)
        if record:
            row["first_divergent_tick"] = tick
        require(tick is None and row["first_divergent_tick"] is None, "archive divergence")
        ep = SimpleNamespace(trace=trace, events=row["events"], result=row)
        comparison = verify_nominal(ep, ref, pin, config)
        if record:
            row["archive_check"] = comparison
        require(comparison == row["archive_check"], "archive error mismatch")
    audit(trace, row, row["events"], state)
    if record:
        row["trace_verified"] = True
    require(row["trace_verified"] is True, "unverified trace")


def batch(root, workers):
    cases = verify()
    root.mkdir(parents=True)
    header = {
        "started_utc": now(),
        "platform": platform.platform(),
        "seal": sha(LOCK / "seal.json"),
        "workers": workers,
    }
    write(root / "run.json", header)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(measure, root, i, c) for i, c in enumerate(cases)]
        hashes = {c["id"]: job.result() for c, job in zip(cases, jobs, strict=True)}
    verify()
    write(
        root / "complete.json", {"ended_utc": now(), "run": sha(root / "run.json"), "pairs": hashes}
    )


def check(root):
    cases = verify()
    end = read(root / "complete.json")
    require(
        end["run"] == sha(root / "run.json")
        and read(root / "run.json")["seal"] == sha(LOCK / "seal.json"),
        "wrong run",
    )
    require(list(end["pairs"]) == [c["id"] for c in cases], "missing or unexpected pairs")
    config, _ = load(DEFAULT)
    pairs = {}
    for i, c in enumerate(cases):
        sid = c["id"]
        path = root / sid
        require(end["pairs"][sid] == sha(path / "pair.json"), "changed pair")
        pair = read(path / "pair.json")
        require(
            all(pair[k] == v for k, v in c.items()) and pair["order"] == list(order(i)),
            "case mismatch",
        )
        pairs[sid] = pair
        if "invalid_reason" in pair:
            continue
        state = np.load(path / "initial.npy")
        require(
            array_hash(state) == pair["state_sha256"] and state[6] * 1000 == pair["settled_mm"],
            "initial state mismatch",
        )
        require(abs(pair["settled_mm"] - c["offset_mm"]) < 0.1, "settling mismatch")
        ref = reference(sid) if i < 3 else None
        if ref:
            np.testing.assert_array_equal(state, ref["state"])
        for arm in order(i):
            row = pair[arm]
            if "invalid_reason" in row:
                continue
            file = path / f"{arm}.npz"
            require(row["file_sha256"] == sha(file), "changed archive")
            with np.load(file) as arrays:
                verify_arm(arm, c, state, dict(arrays), row, config, ref)
    reports = {}
    for suite in REQUIRED_SUITES:
        ids = [c["id"] for c in cases if c["suite"] == suite]
        reports[suite] = summarize(suite, ids, {s: pairs[s] for s in ids})
    return {
        "archive_sha256": sha(root / "complete.json"),
        "reports": reports,
        "gate": strict_gate(reports),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for cmd in ("lock", "sample", "verify"):
        commands.add_parser(cmd)
    run = commands.add_parser("run")
    run.add_argument("path", type=Path)
    run.add_argument("--workers", type=int, default=2, choices=range(1, 9))
    review = commands.add_parser("audit")
    review.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "lock":
        data = inputs()
        LOCK.mkdir()
        write(LOCK / "inputs.json", {"utc": now(), "inputs": data})
    elif args.command == "sample":
        sample()
    elif args.command == "verify":
        print(f"{len(verify())} frozen pairs")
    elif args.command == "run":
        batch(args.path, args.workers)
    else:
        print(json.dumps(check(args.path), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
