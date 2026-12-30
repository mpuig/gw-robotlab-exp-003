"""Independent audit of recorded EXP-003 episodes in the pinned nominal workcell."""

from pathlib import Path

import mujoco as mj
import numpy as np

DT = 0.002
TICKS = np.arange(4001)
PHASE_STARTS = {
    0: "prepare",
    200: "descend",
    600: "close",
    800: "lift",
    1200: "transfer",
    1800: "lower",
    2000: "release",
    2200: "retract",
    2400: "return",
    3000: "hold",
}
PHASE = np.repeat(list(PHASE_STARTS.values()), np.diff([*PHASE_STARTS, len(TICKS)]))


def _first_window(mask, intervals):
    # Both endpoints count: a one-second dwell requires 501 samples.
    windows = np.lib.stride_tricks.sliding_window_view(mask, intervals + 1)
    hits = np.flatnonzero(windows.all(axis=1))
    return int(hits[0]) + intervals if hits.size else None


def _inside(q):
    # Project the oriented block's half-extents onto the world-aligned bin axes.
    w, x, y, z = q[:, 8:12].T
    rotation = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    ).transpose(2, 0, 1)
    radius = np.abs(rotation) @ [0.012, 0.015, 0.015]
    separation = np.abs(q[:, 5:8] - [0, 0.120, 0.035])
    return np.all(separation + radius <= [0.0601, 0.0501, 0.0301], axis=1)


def _contacts(q):
    # Contacts depend on pose, not on the logged flags. Do not advance the simulation.
    model = mj.MjModel.from_xml_path(str(Path(__file__).parent / "assets/workcell.xml"))
    data = mj.MjData(model)
    block = model.geom("block").id
    fingers = {model.geom(name).id for name in ("left", "right")}
    bilateral = np.zeros(len(q), dtype=bool)
    penetration = 0.0
    for tick, pose in enumerate(q):
        data.qpos[:] = pose
        mj.mj_fwdPosition(model, data)
        if data.ncon:
            penetration = max(penetration, float(-data.contact.dist.min()))
            if 600 <= tick < 2200:
                pairs = data.contact.geom
                bilateral[tick] = fingers.issubset(pairs[(pairs == block).any(axis=1)].ravel())
    return bilateral, penetration


def _events(scenario, inside, motion, delivery):
    # Stable sort preserves the supervisor's priority for simultaneous events.
    changes = list(PHASE_STARTS.items())
    if motion is not None:
        changes.append((motion, "motion_completed"))
    for tick in np.flatnonzero(np.diff(inside, prepend=False)):
        changes.append((int(tick), "enter" if inside[tick] else "exit"))
    if delivery is not None:
        changes.append((delivery, "verified_delivery"))
    if motion is None:
        changes.append((4000, "motion_timeout"))
    if delivery is None:
        changes.append((4000, "delivery_timeout"))
    changes.append((4000, "end"))
    return [
        {"scenario": scenario, "tick": tick, "time_s": tick * DT, "type": kind}
        for tick, kind in sorted(changes, key=lambda item: item[0])
    ]


def _equal(name, actual, expected):
    if not np.array_equal(actual, expected):
        raise ValueError(f"{name} mismatch")


def audit(trace: dict, result: dict, events: list, initial: np.ndarray) -> None:
    """Raise on inconsistent samples, events or results; do not rerun the policy or judge."""
    raw, actions = trace["states"], trace["actions"]
    # Pinned mjSTATE_INTEGRATION: time, 12 qpos, 11 qvel, 11 warmstart,
    # 5 ctrl, then 59 applied-force entries. There are no actuator states.
    if raw.shape != (4001, 99) or actions.shape != (800, 5):
        raise ValueError("incomplete states or actions")
    if not np.isfinite(raw).all() or not np.isfinite(actions).all():
        raise ValueError("nonfinite states or actions")
    _equal("initial state", raw[0], initial)
    _equal("ticks", trace["ticks"], TICKS)
    _equal("action_ticks", trace["action_ticks"], TICKS[:-1:5])
    _equal("phase", trace["phase"], PHASE)
    if not np.allclose(raw[:, 0] - raw[0, 0], TICKS * DT, rtol=0, atol=1e-10):
        raise ValueError("state clock mismatch")
    # State k precedes command k. The last command is still applied at state 4000.
    applied = np.repeat(actions, 5, axis=0)
    _equal("ctrl", raw[1:, 35:40], applied)
    if raw[:, 40:].any():
        raise ValueError("unexpected applied forces")

    q = raw[:, 1:13]
    tcp = q[:, [1, 0, 2]]
    opening = q[:, 3] + q[:, 4]
    _equal("tcp", trace["tcp"], tcp)
    _equal("opening", trace["opening"], opening)
    _equal("block_pos", trace["block_pos"], q[:, 5:8])
    quat, logged = q[:, 8:12], trace["block_quat"]
    if logged.shape != quat.shape or not np.allclose(
        np.linalg.norm(quat, axis=1), 1, rtol=0, atol=1e-12
    ):
        raise ValueError("invalid block_quat")
    # Rotation matrix conversion may choose either sign of the unit quaternion.
    sign = np.sign((quat * logged).sum(axis=1, keepdims=True))
    if not np.allclose(quat, sign * logged, rtol=0, atol=1e-12):
        raise ValueError("block_quat mismatch")
    inside = _inside(q)
    _equal("inside", trace["inside"], inside)
    parked = (
        (TICKS >= 3000)
        & (np.abs(tcp - [0, -0.120, 0.140]).max(axis=1) <= 0.002)
        & (np.abs(opening - 0.040) <= 0.001)
        & (np.abs(raw[:, 13:18]).max(axis=1) <= 0.010)
    )
    motion = _first_window(parked, 50)
    delivery = _first_window(inside, 500)
    if events != _events(result["scenario"], inside, motion, delivery):
        raise ValueError("events mismatch")

    bilateral, penetration = _contacts(q)
    _equal("bilateral", trace["bilateral"], bilateral)
    error = np.abs(q[:-1, [1, 0, 2, 3, 4]] - applied)
    lift = PHASE == "lift"
    completed, delivered = motion is not None, delivery is not None
    expected = {
        "valid": True,
        "controller": "nominal",
        "parameters": {"opening_mm": 40.0},
        "M": completed,
        "D": delivered,
        "classification": ("completed" if completed else "incomplete")
        + ("_delivered" if delivered else "_missed"),
        "motion_timeout": not completed,
        "delivery_timeout": not delivered,
        "motion_s": motion * DT if completed else None,
        "delivery_s": delivery * DT if delivered else None,
        "inside_at_deadline": bool(inside[-1]),
        "exited_after_verification": delivered and not inside[delivery:].all(),
        "max_tracking_m": {p: float(error[PHASE[:-1] == p].max()) for p in PHASE_STARTS.values()},
        "bilateral_lift_ticks": int(bilateral[lift].sum()),
        "lift_peak_m": float(q[lift, 7].max()),
        "min_opening_m": float(opening.min()),
        "max_penetration_m": penetration,
    }
    for key, value in expected.items():
        if type(result[key]) is not type(value) or result[key] != value:
            raise ValueError(f"result {key} mismatch")
