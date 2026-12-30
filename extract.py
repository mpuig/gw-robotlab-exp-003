"""One-time extraction from a read-only EXP-001 checkout; not needed to run the pilot."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from pilot import ROOT, STARTS, sha

COMMIT = "2fd8fc0d556e6811d02370a5a101ed78cfb90c19"


def extract(upstream):
    archive = upstream / "runs/exp001-v1"
    manifest = json.loads((archive / "manifest.json").read_text())
    if manifest["status"] != "completed" or not manifest["official"]:
        raise ValueError("expected completed EXP-001 archive")
    pins = {
        "source_commit": COMMIT,
        "archive": "gw-robotlab-exp-001/runs/exp001-v1",
        "manifest_sha256": sha(archive / "manifest.json"),
        "archive_metadata": {k: manifest[k] for k in ("utc", "versions", "system", "git_revision")},
        "upstream_sha256": {},
        "starts": {},
    }
    for path in [
        *sorted(ROOT.glob("src/robot_lab/*.py")),
        ROOT / "assets/workcell.xml",
        ROOT / "configs/exp001.toml",
    ]:
        rel = str(path.relative_to(ROOT))
        key = rel if rel.startswith("src/") else path.name
        committed = subprocess.check_output(["git", "-C", upstream, "show", f"{COMMIT}:{rel}"])
        if (
            path.read_bytes() != committed
            or sha(path) != manifest["sha256"][key]
            or sha(path) != sha(archive / "frozen" / key)
        ):
            raise ValueError(f"source mismatch: {rel}")
        pins["upstream_sha256"][rel] = sha(path)

    dest = ROOT / "fixtures"
    dest.mkdir()
    for sid in STARTS:
        episode = archive / "episodes" / sid / "nominal"
        result = json.loads((episode / "result.json").read_text())
        events = [json.loads(line) for line in (episode / "events.jsonl").read_text().splitlines()]
        initial = archive / "initial" / f"{sid}.npz"
        if (
            result["scenario"] != sid
            or result["controller"] != "nominal"
            or not result["valid"]
            or sha(initial) != result["initial_sha256"]
        ):
            raise ValueError(f"invalid nominal record: {sid}")
        fixture = dest / f"{sid}.npz"
        with np.load(initial) as start, np.load(episode / "trajectory.npz") as trace:
            np.testing.assert_array_equal(trace["states"][0], start["state"])
            keys = ("ticks", "action_ticks", "actions", "block_pos", "block_quat")
            np.savez_compressed(
                fixture,
                state=start["state"],
                mask=start["mask"],
                **{key: trace[key] for key in keys},
            )
        pins["starts"][sid] = {
            "archive_sha256": {
                str(p.relative_to(archive)): sha(p)
                for p in (
                    initial,
                    episode / "trajectory.npz",
                    episode / "result.json",
                    episode / "events.jsonl",
                )
            },
            "fixture_sha256": sha(fixture),
            "nominal": {
                k: result[k]
                for k in ("offset_mm", "M", "D", "classification", "motion_s", "delivery_s")
            },
            "events": [[e["type"], e["tick"]] for e in events],
        }
    (dest / "pins.json").write_text(json.dumps(pins, indent=2) + "\n")


if __name__ == "__main__":
    extract(Path(sys.argv[1]))
