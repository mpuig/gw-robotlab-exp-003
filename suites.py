"""EXP-003 case construction. Call build only after the protocol freeze."""

import csv
import hashlib
import random
from decimal import Decimal
from pathlib import Path

from paired_metrics import PILOT_IDS

PUBLISHED = Path(__file__).resolve().parent / "fixtures/exp001-v1.csv"
PUBLISHED_SHA256 = "6c817fea53dc7a9942391e05f003fdbe81b774a5196dfd49734cb10b615719ee"
UNITS_PER_MM = 1_000_000_000
STRATUM_WIDTH = UNITS_PER_MM // 10


def _published() -> dict[str, int]:
    data = PUBLISHED.read_bytes()
    if hashlib.sha256(data).hexdigest() != PUBLISHED_SHA256:
        raise ValueError("EXP-001 scenario CSV differs from the published freeze")
    return {
        row["scenario"]: int(Decimal(row["offset_mm"]) * UNITS_PER_MM)
        for row in csv.DictReader(data.decode("ascii").splitlines())
    }


def _case(sid: str, suite: str, offset: int, anchor: str | None = None, delta: int | None = None):
    # Convert to numeric millimeters only at the output boundary.
    return {
        "id": sid,
        "suite": suite,
        "offset_mm": offset / UNITS_PER_MM,
        "anchor": anchor,
        "delta_mm": None if delta is None else delta / UNITS_PER_MM,
    }


def _local_cases(starts: dict[str, int], used: set[int]) -> list[dict]:
    cases = []
    for anchor in PILOT_IDS:
        for magnitude in (50_000_000, 100_000_000, 250_000_000, 500_000_000, UNITS_PER_MM):
            for delta in (magnitude, -magnitude):
                offset = starts[anchor] + delta
                if offset in used:
                    raise ValueError(f"duplicate local offset at {anchor}, delta {delta} units")
                used.add(offset)
                cases.append(_case(f"L{len(cases) + 1:03d}", "local", offset, anchor, delta))
    return cases


def _draw(
    rng: random.Random, low: int, high: int, used: set[int], sid: str, exclusions: list
) -> int:
    while True:
        offset = rng.randrange(low, high)
        if offset not in used:
            used.add(offset)
            return offset
        exclusions.append({"id": sid, "offset_mm": offset / UNITS_PER_MM})


def build(seed: int) -> dict:
    """Return known, then local (+ before −), then ascending-stratum cases."""
    if type(seed) is not int:
        raise TypeError("seed must be an integer")
    starts = _published()
    used = set(starts.values())
    cases = [_case(sid, "known", starts[sid]) for sid in PILOT_IDS]
    cases.extend(_local_cases(starts, used))
    rng = random.Random(seed)
    exclusions = []
    for index in range(400):
        sid = f"H{index + 1:03d}"
        low = -20 * UNITS_PER_MM + index * STRATUM_WIDTH
        offset = _draw(rng, low, low + STRATUM_WIDTH, used, sid, exclusions)
        cases.append(_case(sid, "held_out", offset))
    return {"seed": seed, "cases": cases, "exclusions": exclusions}
