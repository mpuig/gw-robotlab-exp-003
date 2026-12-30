"""Integration state is authoritative. Never call forward on a running trajectory."""

import mujoco as mj
import numpy as np

MASK = int(mj.mjtState.mjSTATE_INTEGRATION)
# Stage order in the tree is Y,X,Z. Actuators and public observations are X,Y,Z.
ORDER = [1, 0, 2, 3, 4]


def snapshot(m, d):
    a = np.empty(mj.mj_stateSize(m, MASK))
    mj.mj_getState(m, d, a, MASK)
    return a


def restore(m, state):
    d = mj.MjData(m)
    mj.mj_setState(m, d, state, MASK)
    return d


def forward(m, d, aux):
    aux.time = d.time
    aux.qpos[:] = d.qpos
    aux.qvel[:] = d.qvel
    aux.ctrl[:] = d.ctrl
    mj.mj_forward(m, aux)


def check(d, time):
    if d.warning.number.any() or not np.isfinite(d.qpos).all() or abs(d.time - time) > 1e-8:
        raise RuntimeError(f"unstable physics or clock at {time}: {d.warning.number}")


def prepare(m, offset_mm, steps):
    d = mj.MjData(m)
    d.ctrl[:] = [0, -0.12, 0.14, 0.020, 0.020]
    d.qpos[ORDER] = d.ctrl
    d.joint("free").qpos[0] = offset_mm / 1000
    mj.mj_step(m, d, nstep=steps)
    check(d, steps * m.opt.timestep)
    if max(abs(d.qvel)) > 1e-5 or not np.allclose(
        d.qpos[5:8], [offset_mm / 1000, -0.12, 0.015], atol=0.0001
    ):
        raise RuntimeError("block did not settle at requested pickup")
    return snapshot(m, d)
