"""Consistency checks on the release artifacts; no new draws or episodes."""

import csv
from collections import Counter

import pytest

import evaluate
from evaluate import ROOT, order, read, verify
from paired_metrics import strict_gate
from plot_pairs import plot

EVIDENCE = ROOT / "evidence/v1"


def test_outcomes_and_freeze():
    cases = verify()
    with (EVIDENCE / "pairs.csv").open() as f:
        rows = list(csv.DictReader(f))
    data = read(EVIDENCE / "audit.json")
    assert strict_gate(data["reports"]) == data["gate"]
    assert data["gate"]["passes"] is False
    for i, (case, row) in enumerate(zip(cases, rows, strict=True)):
        assert case["id"] == row["id"] and case["suite"] == row["suite"]
        assert float(row["offset_mm"]) == case["offset_mm"]
        assert row["first_policy"] == order(i)[-2]
        assert row["invalid_reason"] == "" and row["motion"] == "both"
        assert row["baseline_motion_s"] == row["candidate_motion_s"] == "6.118"
        for arm in ("baseline", "candidate"):
            assert row[arm + "_delivery_timeout"] == str(not row[arm + "_delivery_s"])
        b, c = bool(row["baseline_delivery_s"]), bool(row["candidate_delivery_s"])
        outcome = ("neither", "fixed", "regressed", "both")[2 * b + c]
        assert (
            row["delivery"]
            == outcome
            == data["reports"][case["suite"]]["delivery"]["transitions"][case["id"]]
        )
        if i < 3:
            assert row["baseline_states_sha256"] == row["replay_states_sha256"]
    counts = Counter((r["suite"], r["delivery"]) for r in rows)
    for suite, expected in [
        ("known", [1, 1, 1, 0]),
        ("local", [11, 9, 7, 3]),
        ("held_out", [159, 10, 11, 220]),
    ]:
        assert [counts[suite, k] for k in ("both", "fixed", "regressed", "neither")] == expected
    assert (EVIDENCE / "edges.svg").read_text() == plot()


def test_altered_roster_refused(tmp_path, monkeypatch):
    for p in evaluate.LOCK.iterdir():
        if p.is_file():
            (tmp_path / p.name).write_bytes(p.read_bytes())
    monkeypatch.setattr(evaluate, "LOCK", tmp_path)
    with (tmp_path / "roster.json").open("a") as f:
        f.write(" ")
    with pytest.raises(ValueError, match="roster or lock changed"):
        verify()


def test_no_overwrite(tmp_path):
    with pytest.raises(FileExistsError):
        evaluate.batch(tmp_path, 1)
