"""Pre-freeze checks: published anchors and synthetic inputs only."""

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, call

import suites


def test_published_offsets_match_pilot_anchors():
    pins = json.loads(
        (Path(__file__).parent / "fixtures/pins.json").read_text(), parse_float=Decimal
    )
    starts = suites._published()
    assert list(starts) == [f"S{i:03d}" for i in range(1, 101)]
    assert len(set(starts.values())) == 100
    assert suites.PILOT_IDS == tuple(pins["starts"]) == ("S030", "S071", "S072")
    for sid, record in pins["starts"].items():
        assert starts[sid] == record["nominal"]["offset_mm"] * 1_000_000_000


def test_synthetic_local_cases():
    starts = {"S030": 30_000_000_001, "S071": 40_000_000_002, "S072": 50_000_000_003}
    used = set(starts.values())
    cases = suites._local_cases(starts, used)
    assert [case["id"] for case in cases] == [f"L{i:03d}" for i in range(1, 31)]
    deltas = [0.05, -0.05, 0.10, -0.10, 0.25, -0.25, 0.50, -0.50, 1.00, -1.00]
    for index, case in enumerate(cases):
        anchor = tuple(starts)[index // 10]
        assert case["suite"] == "local"
        assert case["anchor"] == anchor
        assert case["delta_mm"] == deltas[index % 10]
        offset = Decimal(str(case["offset_mm"])) * 1_000_000_000
        assert offset == starts[anchor] + Decimal(str(case["delta_mm"])) * 1_000_000_000
        assert offset in used
    assert len(used) == 33


def test_synthetic_rejections_logged_and_redrawn_in_same_interval():
    low = 90_000_000_000
    rng = Mock()
    rng.randrange.side_effect = [low, low + 1, low + 2]
    used = {low, low + 1}
    exclusions = []
    assert suites._draw(rng, low, low + 3, used, "synthetic", exclusions) == low + 2
    assert rng.randrange.call_args_list == [call(low, low + 3)] * 3
    assert exclusions == [
        {"id": "synthetic", "offset_mm": 90.0},
        {"id": "synthetic", "offset_mm": 90.000000001},
    ]
    assert used == {low, low + 1, low + 2}
