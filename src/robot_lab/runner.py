"""A single clock for batch, viewer and open-loop replay."""

import json

import mujoco as mj
import numpy as np

from .controller import PHASES, Observation, Schedule, Scripted
from .evaluation import Evaluator
from .simulation import MASK, ORDER, check, forward, restore


def dump(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


class Episode:
    def __init__(self, m, c, initial, name, scenario, offset, actions=None):
        self.m, self.c, self.initial = m, c, initial
        self.name, self.scenario, self.offset = name, scenario, offset
        self.recorded = actions

    def stream(self, camera=None, frames=None):
        m, c, name = self.m, self.c, self.name
        dt = c["dt_s"]
        n = round(c["deadline_s"] / dt)
        stride = c["control_every_steps"]
        d = restore(m, self.initial)
        t0 = d.time
        aux = mj.MjData(m)
        schedule = Schedule(c)
        if self.recorded is None:
            policy = Scripted(c, name)
            policy.reset()
        judge = Evaluator(c, name, m)
        tcp = aux.site("tcp").xpos
        block = aux.geom("block")
        goal = aux.site("interior")
        fingers = {m.geom(s).id for s in ["left", "right"]}
        block_id = m.geom("block").id

        def array(cols):
            return np.empty((n + 1, cols))

        self.trace = a = {
            "ticks": np.arange(n + 1),
            "states": array(len(self.initial)),
            "action_ticks": np.arange(0, n, stride),
            "actions": np.empty((n // stride, 5)),
            "tcp": array(3),
            "opening": np.empty(n + 1),
            "block_pos": array(3),
            "block_quat": array(4),
            "inside": np.empty(n + 1, bool),
            "phase": np.empty(n + 1, "U12"),
            "bilateral": np.zeros(n + 1, bool),
        }
        tracking = {phase: 0.0 for phase in PHASES}
        penetration = 0.0
        if camera:
            frames.mkdir(parents=True)
        prev = None
        for k in range(n + 1):
            self.tick = k
            check(d, t0 + k * dt)
            mj.mj_getState(m, d, a["states"][k], MASK)
            if not np.isfinite(a["states"][k]).all():
                raise RuntimeError(f"nonfinite tick {k}")
            forward(m, d, aux)
            phase = schedule.phase(k)
            if phase != prev:
                judge.event(k, phase)
            gap = float(d.qpos[3] + d.qpos[4])
            a["phase"][k] = phase
            a["tcp"][k] = tcp
            a["opening"][k] = gap
            a["block_pos"][k] = block.xpos
            mj.mju_mat2Quat(a["block_quat"][k], block.xmat)
            a["inside"][k] = judge.update(
                k,
                phase,
                tcp,
                gap,
                d.qvel[:5],
                block.xpos,
                block.xmat.reshape(3, 3),
                goal.xpos,
                goal.xmat.reshape(3, 3),
            )
            if aux.ncon:
                contacts = aux.contact
                penetration = max(penetration, float(-contacts.dist.min()))
                if phase in ("close", "lift", "transfer", "lower", "release"):
                    pairs = contacts.geom
                    touching = pairs[(pairs == block_id).any(axis=1)]
                    a["bilateral"][k] = fingers.issubset(touching.ravel())
            if camera and (k % c["capture_every_steps"] == 0 or k == n):
                camera.save(aux, frames / f"{k:06}.png")
            status = ""
            if phase != prev or k == n:
                status = f"{name} {self.offset:+g} mm {k * dt:.3f}s {phase} M={judge.motion.first is not None} D={judge.delivery.first is not None}"
            yield aux, status
            prev = phase
            if k == n:
                break
            if k % stride == 0:
                if self.recorded is None:
                    obs = Observation(k, tuple(d.qpos[ORDER]), tuple(d.qvel[ORDER]), phase)
                    cmd = policy.act(obs).targets_m
                else:
                    cmd = self.recorded[k // stride]
                d.ctrl[:] = cmd
                a["actions"][k // stride] = cmd
            tracking[phase] = max(tracking[phase], float(max(abs(d.qpos[ORDER] - d.ctrl))))
            mj.mj_step(m, d)

        self.result = judge.result()
        for key in ("motion_timeout", "delivery_timeout"):
            if self.result[key]:
                judge.event(n, key)
        judge.event(n, "end")
        self.events = [dict(e, scenario=self.scenario) for e in judge.events]
        lift = a["phase"] == "lift"
        self.result.update(
            scenario=self.scenario,
            controller=name,
            offset_mm=self.offset,
            parameters=c["controllers"][name],
            valid=True,
            max_tracking_m=tracking,
            bilateral_lift_ticks=int(a["bilateral"][lift].sum()),
            lift_peak_m=float(a["block_pos"][lift, 2].max()),
            min_opening_m=float(a["opening"].min()),
            max_penetration_m=penetration,
        )

    def run(self, *args):
        for _ in self.stream(*args):
            pass
        return self.result
