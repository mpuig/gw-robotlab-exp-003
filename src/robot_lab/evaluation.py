"""Independent measurements at states, not control updates or camera frames."""

from itertools import product

import numpy as np

from .controller import PHASES

SIGNS = np.array(list(product((-1, 1), repeat=3)))


def inside(corners, p, R, center, axes, half, epsilon):
    # Rows of corners: transpose the column-vector formula in the protocol.
    local = (corners @ R.T + (p - center)) @ axes
    return bool((np.abs(local) <= half + epsilon).all())


def classify(M, D):
    return ("completed" if M else "incomplete") + ("_delivered" if D else "_missed")


class Window:
    def __init__(self, intervals):
        self.intervals = intervals
        self.enter = self.first = None

    def update(self, k, ok):
        if not ok:
            self.enter = None
        elif self.enter is None:
            self.enter = k
        elif self.first is None and k - self.enter >= self.intervals:
            self.first = k
        return self.first == k


class Evaluator:
    def __init__(self, c, name, m):
        self.c = c
        self.dt = c["dt_s"]
        self.gap = c["controllers"][name]["opening_mm"] / 1000
        self.corners = SIGNS * m.geom("block").size
        self.half = m.site("interior").size
        self.delivery = Window(round(c["dwell_s"] / self.dt))
        self.motion = Window(round(c["motion_dwell_s"] / self.dt))
        self.phases = set()
        self.events = []
        self.inside = self.exited = False

    def event(self, k, kind):
        self.events.append({"type": kind, "tick": k, "time_s": k * self.dt})

    def update(self, k, phase, tcp, gap, velocity, p, R, center, axes):
        c = self.c
        self.phases.add(phase)
        parked = (
            phase == "hold"
            and self.phases.issuperset(PHASES)
            and abs(gap - self.gap) <= c["opening_tol_m"]
            and max(abs(velocity)) <= c["velocity_tol_m_s"]
            and max(abs(tcp - c["park_m"])) <= c["tcp_tol_m"]
        )
        if self.motion.update(k, parked):
            self.event(k, "motion_completed")
        ok = inside(self.corners, p, R, center, axes, self.half, c["geometry_epsilon_m"])
        if ok != self.inside:
            self.event(k, "enter" if ok else "exit")
            self.inside = ok
        if self.delivery.update(k, ok):
            self.event(k, "verified_delivery")
        if not ok and self.delivery.first is not None:
            self.exited = True
        return ok

    def result(self):
        a, b = self.motion.first, self.delivery.first
        M, D = a is not None, b is not None
        return {
            "M": M,
            "D": D,
            "classification": classify(M, D),
            "motion_timeout": not M,
            "delivery_timeout": not D,
            "motion_s": a * self.dt if M else None,
            "delivery_s": b * self.dt if D else None,
            "inside_at_deadline": self.inside,
            "exited_after_verification": self.exited,
        }
