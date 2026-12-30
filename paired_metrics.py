"""Preparation only: summarize audited EXP-003 pairs, without running a policy."""

import json
import math
from collections.abc import Iterable
from pathlib import Path

PILOT_IDS = ("S030", "S071", "S072")
REQUIRED_SUITES = ("known", "local", "held_out")
ENDPOINTS = {"delivery": "D", "motion": "M"}
TRANSITIONS = {
    (True, True): "both",
    (False, True): "fixed",
    (True, False): "regressed",
    (False, False): "neither",
}


def _finite(value: object) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _validate_arm(name: str, arm: dict | None, archive: bool) -> None:
    if not isinstance(arm, dict):
        raise TypeError(f"{name}: missing or malformed arm")
    if arm.get("invalid_reason") is not None:
        raise ValueError(f"{name}: {arm['invalid_reason']}")
    if arm.get("trace_verified") is not True:
        raise ValueError(f"{name}: trace not verified")
    if archive:
        check = arm.get("archive_check")
        if not isinstance(check, dict) or check.get("verified") is not True:
            raise ValueError(f"{name}: archive check not verified")
    for endpoint, flag in ENDPOINTS.items():
        time_key = f"{endpoint}_s"
        if type(arm.get(flag)) is not bool or time_key not in arm:
            raise ValueError(f"{name}: missing or malformed {flag}/{time_key}")
        time = arm[time_key]
        if arm[flag]:
            if not _finite(time) or not 0 <= time <= 8:
                raise ValueError(f"{name}: invalid {time_key}")
        elif time is not None:
            raise ValueError(f"{name}: unexpected {time_key}")


def _validate_pair(pair: dict | None, check_replay: bool) -> None:
    if not isinstance(pair, dict):
        raise TypeError("missing or malformed pair")
    if pair.get("invalid_reason") is not None:
        raise ValueError(str(pair["invalid_reason"]))
    if not _finite(pair.get("offset_mm")):
        raise ValueError("missing or invalid offset_mm")
    _validate_arm("BASELINE", pair.get("BASELINE"), archive=check_replay)
    _validate_arm("CANDIDATE", pair.get("CANDIDATE"), archive=False)
    if check_replay:
        _validate_arm("REPLAY", pair.get("REPLAY"), archive=True)
        classification = pair["REPLAY"].get("classification")
        if not isinstance(classification, str) or not classification:
            raise ValueError("REPLAY: missing or malformed classification")
        for key in ("M", "D", "classification"):
            if pair["REPLAY"][key] != pair["BASELINE"].get(key):
                raise ValueError(f"REPLAY/BASELINE mismatch: {key}")


def _endpoint(valid: dict[str, dict], endpoint: str, flag: str) -> dict:
    counts = dict.fromkeys(TRANSITIONS.values(), 0)
    transitions = {}
    differences = {}
    for sid, pair in valid.items():
        baseline, candidate = pair["BASELINE"], pair["CANDIDATE"]
        change = TRANSITIONS[baseline[flag], candidate[flag]]
        counts[change] += 1
        transitions[sid] = change
        if change == "both":
            key = f"{endpoint}_s"
            differences[sid] = candidate[key] - baseline[key]

    n = len(valid)
    baseline_count = counts["both"] + counts["regressed"]
    candidate_count = counts["both"] + counts["fixed"]
    return {
        "counts": counts,
        "transitions": transitions,
        "baseline_count": baseline_count,
        "candidate_count": candidate_count,
        "baseline_rate": baseline_count / n if n else None,
        "candidate_rate": candidate_count / n if n else None,
        "net_change": (counts["fixed"] - counts["regressed"]) / n if n else None,
        "paired_differences_s": differences,
    }


def summarize(suite: str, expected_ids: Iterable[str], starts: dict[str, dict]) -> dict:
    """Summarize one suite against its independent roster, retaining invalid IDs."""
    if suite not in REQUIRED_SUITES:
        raise ValueError("unknown suite")
    expected_ids = tuple(expected_ids)
    if len(set(expected_ids)) != len(expected_ids):
        raise ValueError("duplicate expected ID")
    if starts.keys() - set(expected_ids):
        raise ValueError("unexpected start outside suite")
    valid, invalid = {}, {}
    for sid in expected_ids:
        pair = starts.get(sid)
        try:
            _validate_pair(pair, check_replay=suite == "known")
        except (TypeError, ValueError) as error:
            invalid[sid] = str(error)
        else:
            valid[sid] = starts[sid]
    return {
        "suite": suite,
        "expected_pairs": len(expected_ids),
        "valid_pairs": len(valid),
        "invalid_count": len(invalid),
        "invalid_pairs": invalid,
        "offsets_mm": {sid: pair["offset_mm"] for sid, pair in valid.items()},
        **{name: _endpoint(valid, name, flag) for name, flag in ENDPOINTS.items()},
    }


def strict_gate(reports: dict[str, dict]) -> dict:
    """Check the draft replacement conditions without pooling rates across suites."""
    if any(
        name not in REQUIRED_SUITES or report["suite"] != name for name, report in reports.items()
    ):
        raise ValueError("unexpected or mislabeled suite")
    blockers = []
    has_fix = False
    for suite in REQUIRED_SUITES:
        report = reports.get(suite)
        if not report or not report["expected_pairs"]:
            blockers.append(f"{suite}: absent or empty")
            continue
        if report["invalid_pairs"]:
            blockers.append(f"{suite}: invalid pairs")
        if report["delivery"]["counts"]["fixed"]:
            has_fix = True
        for endpoint in ENDPOINTS:
            for sid, change in report[endpoint]["transitions"].items():
                if change == "regressed":
                    blockers.append(f"{suite}: {endpoint} regression at {sid}")
    if not has_fix:
        blockers.append("no delivery fix")
    return {"passes": not blockers, "blockers": blockers}


def pilot_report() -> dict:
    """Read only the existing development pilot, never run or discover cases."""
    pilot = json.loads(Path(__file__).with_name("results.json").read_text())
    if pilot["scope"] != "EXP-003 DEVELOPMENT only":
        raise ValueError("not the development pilot")
    known = summarize("known", PILOT_IDS, pilot["starts"])
    return {
        "scope": "Preparation only: known development pilot, not an evaluation",
        "known": known,
        "draft_gate": strict_gate({"known": known}),
    }


if __name__ == "__main__":
    print(json.dumps(pilot_report(), indent=2, allow_nan=False))
