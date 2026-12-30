"""Read two instants from reproduced pilot traces after matching the recorded hashes."""

import csv
import hashlib
import json
import sys

import numpy as np

from pilot import DEFAULT, ROOT, STARTS, Episode, candidate_commands, load, sha


def measurements():
    saved = json.loads((ROOT / "results.json").read_text())
    pins = json.loads((ROOT / "fixtures/pins.json").read_text())
    for name, digest in {**saved["sha256"], **pins["upstream_sha256"]}.items():
        if sha(ROOT / name) != digest:
            raise ValueError(f"Pilot input changed: {name}")
    config, model = load(DEFAULT)
    for sid in STARTS:
        case = saved["starts"][sid]
        with np.load(ROOT / "fixtures" / f"{sid}.npz") as data:
            state = data["state"]
        for arm in ("BASELINE", "CANDIDATE"):
            commands = candidate_commands(config) if arm == "CANDIDATE" else None
            episode = Episode(
                model, config, state.copy(), "nominal", sid, case["offset_mm"], commands
            )
            result = episode.run()
            trace = episode.trace
            for key in ("actions", "states"):
                digest = hashlib.sha256(trace[key].tobytes()).hexdigest()
                if digest != case[arm][key + "_sha256"]:
                    raise ValueError(f"{sid} {arm}: {key} differ from the recorded pilot")
            if result["classification"] != case[arm]["classification"]:
                raise ValueError(f"{sid} {arm}: classification changed")
            close, transfer = 600, 1200  # State at each boundary, before the new command.
            block_x = trace["block_pos"][close, 0]
            tcp_x = trace["tcp"][close, 0]
            values = (
                block_x,
                tcp_x,
                block_x - tcp_x,
                trace["opening"][close],
                trace["block_pos"][transfer, 2],
            )
            yield [sid, arm, *(f"{v * 1000:.6f}" for v in values), result["classification"]]


if __name__ == "__main__":
    rows = list(measurements())
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        [
            "scenario",
            "controller",
            "block_x_mm_1.2s",
            "tcp_x_mm_1.2s",
            "block_minus_tcp_x_mm_1.2s",
            "opening_mm_1.2s",
            "block_center_z_mm_2.4s",
            "classification",
        ]
    )
    out.writerows(rows)
