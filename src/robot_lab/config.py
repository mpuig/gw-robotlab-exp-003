import tomllib
from pathlib import Path

import mujoco as mj
import numpy as np

from .controller import PHASES, Scripted

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "configs/exp001.toml"


def read(path):
    return tomllib.loads(path.read_text())


def load(path, scene=None):
    c = read(path)
    keys = {
        "experiment",
        "protocol_version",
        "scene",
        "seed",
        "scenarios",
        "offset_min_mm",
        "offset_max_mm",
        "dt_s",
        "control_every_steps",
        "deadline_s",
        "dwell_s",
        "settle_s",
        "geometry_epsilon_m",
        "camera",
        "capture_every_steps",
        "controllers",
        "motion_dwell_s",
        "tcp_tol_m",
        "opening_tol_m",
        "velocity_tol_m_s",
        "park_m",
        "pickup_z_m",
        "release_z_m",
        "bin_y_m",
        "closed_mm",
        "phase_ends_s",
        "replay_position_m",
        "replay_angle_rad",
    }
    if set(c) != keys or set(c["controllers"]) != {"nominal", "wide"}:
        raise ValueError(f"unexpected or missing parameters: {set(c) ^ keys}; check controllers")
    for k in ("seed", "scenarios", "control_every_steps", "capture_every_steps"):
        if type(c[k]) is not int or c[k] <= 0:
            raise ValueError(k)
    for k in keys - {"experiment", "protocol_version", "scene", "camera", "controllers"}:
        a = np.asarray(c[k])
        shape = {"phase_ends_s": (len(PHASES),), "park_m": (3,)}.get(k, ())
        if a.shape != shape or a.dtype.kind not in "ifu" or not np.isfinite(a).all():
            raise ValueError(k)
        if k not in ("offset_min_mm", "park_m") and (a <= 0).any():
            raise ValueError(k)
    if not -100 <= c["offset_min_mm"] < c["offset_max_mm"] <= 100:
        raise ValueError("offset range in mm")
    m = mj.MjModel.from_xml_path(str(scene or path.parent / c["scene"]))
    m.camera(c["camera"])
    if c["dt_s"] != m.opt.timestep:
        raise ValueError("timestep mismatch")
    if c["experiment"] != "EXP-001" or c["protocol_version"] != "1.0":
        raise ValueError("protocol")
    for t in [*c["phase_ends_s"], c["settle_s"], c["dwell_s"], c["motion_dwell_s"]]:
        if abs(t / c["dt_s"] - round(t / c["dt_s"])) > 1e-8:
            raise ValueError("fractional tick")
    ends = np.array(c["phase_ends_s"])
    if (
        ends[-1] != c["deadline_s"]
        or min(np.diff(ends)) <= 0
        or any(np.rint(ends / c["dt_s"]) % c["control_every_steps"])
    ):
        raise ValueError("phase boundaries must align with control ticks and deadline")
    for name, v in c["controllers"].items():
        if set(v) != {"opening_mm"} or not 18 <= v["opening_mm"] <= 60:
            raise ValueError(name)
        points = np.array(Scripted(c, name).points)
        if not (
            (points >= m.actuator_ctrlrange[:, 0]) & (points <= m.actuator_ctrlrange[:, 1])
        ).all():
            raise ValueError("unreachable command (check SI units)")
    return c, m


def scenarios(c, suite, offset=0):
    if suite == "demo":
        if not -100 <= offset <= 100:
            raise ValueError("offset outside bench")
        xs = [offset]
    elif suite == "dev":
        xs = [0] + [sign * x for x in (6, 8, 12, 16, 20) for sign in (-1, 1)]
    else:
        n = c["scenarios"]
        u = np.random.Generator(np.random.PCG64(c["seed"])).random(n)
        xs = c["offset_min_mm"] + (np.arange(n) + u) * (
            (c["offset_max_mm"] - c["offset_min_mm"]) / n
        )
    return "scenario,offset_mm\n" + "".join(f"S{i:03},{x:.9f}\n" for i, x in enumerate(xs, 1))
