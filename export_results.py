"""Export compact evidence from a verified archive. No additional simulations."""

import argparse
import csv
from pathlib import Path

from evaluate import check, order, read, require, verify, write


def export(root: Path, out: Path):
    out.mkdir(parents=True)
    data = check(root)
    write(out / "audit.json", data)
    write(
        out / "run.json",
        {**read(root / "run.json"), "ended_utc": read(root / "complete.json")["ended_utc"]},
    )
    rows, timings = [], []
    for i, case in enumerate(verify()):
        sid = case["id"]
        pair = read(root / sid / "pair.json")
        report = data["reports"][case["suite"]]
        row = {
            **case,
            "settled_mm": pair.get("settled_mm"),
            "state_sha256": pair.get("state_sha256"),
            "first_policy": next(a for a in order(i) if a != "REPLAY"),
            "invalid_reason": report["invalid_pairs"].get(sid),
        }
        for endpoint in ("motion", "delivery"):
            values = report[endpoint]
            row[endpoint] = values["transitions"].get(sid)
            delta = values["paired_differences_s"].get(sid)
            row[endpoint + "_delta_ms"] = None if delta is None else round(delta * 1000)
        for arm in order(i):
            info = pair.get(arm, {})
            for key in (
                "classification",
                "motion_s",
                "delivery_s",
                "motion_timeout",
                "delivery_timeout",
                "actions_sha256",
                "states_sha256",
            ):
                row[arm.lower() + "_" + key] = info.get(key)
            timings.append({"id": sid, "arm": arm, "wall_s": info.get("wall_s")})
        rows.append(row)
    for name, values in [("pairs", rows), ("timings", timings)]:
        with (out / f"{name}.csv").open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=values[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(values)
    return rows


def compare(actual, published):
    require(
        (actual / "pairs.csv").read_bytes() == (published / "pairs.csv").read_bytes(),
        "pair or trace hash mismatch",
    )
    for key in ("reports", "gate"):
        require(read(actual / "audit.json")[key] == read(published / "audit.json")[key], key)
    print("All paired outcomes, action and state hashes, and audit metrics match.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    export(args.run, args.out)
    if args.compare:
        compare(args.out, args.compare)
