# Robot Lab EXP-003 — One millimeter, 21 changed outcomes

Moving the pickup target 1 mm to the right fixed 10 missed deliveries and lost
11 previously successful ones in 400 held-out simulated starts. The total went
from 170 to 169. **Keep the baseline under the no-regressions rule.**

[Technical report](evidence/v1/report.md) · [Protocol](EVALUATION.md) ·
[Paired results](evidence/v1/pairs.csv) · [Frozen cases](freeze/roster.json)

![The same 1 mm change loses deliveries on the left and gains them on the right.](evidence/v1/edges.svg)

## Reproduce the evaluation

Use a fresh output path with [uv](https://docs.astral.sh/uv/). The supplied
freeze is the input. **Do not run lock or sample** to reproduce these cases.
The local archive needs about 1 GiB. No other checkout or renderer is required.

```sh
uv sync --frozen
uv run --frozen python evaluate.py verify
uv run --frozen python evaluate.py run runs/reproduction --workers 4
uv run --frozen python export_results.py runs/reproduction runs/export --compare evidence/v1
uv run --frozen python -m pytest -q
```

The export audits every archived trace before comparison. Use
`uv run --frozen python evaluate.py audit runs/reproduction` to audit alone.
The strict comparison includes state hashes. If a platform gives different
floating-point results, inspect the exported pairs and replay tolerances
before interpreting the difference. Wall times and the archive digest are
run-specific. The original evidence was recorded on macOS arm64. Use
`uv run --frozen python plot_pairs.py` to emit the figure to stdout.

## Development pilot

The +1 mm pickup shift **lost S030 and gained S072**. Both controllers delivered
on S071. Each delivered on two of the three known starts. This is a trade-off,
not evidence of an improvement. The pilot used only the three known starts.
No tuning followed the comparison.

| Start | Block X offset (mm) | REPLAY | BASELINE | CANDIDATE |
| --- | ---: | ---: | ---: | ---: |
| S030 | −8.173614649 | 5.266 s | 5.266 s | Miss |
| S071 | +8.144516021 | 5.264 s | 5.264 s | 5.264 s |
| S072 | +8.794128137 | Miss | Miss | 5.264 s |

Times are first verified delivery (D): all eight block corners inside the bin
for one continuous second. A miss means no verification by 8 s. Motion (M)
completed at 6.118 s in every episode, including the misses. See the
[pre-run protocol](PROTOCOL.md) and [recorded results](results.json).

## Reproduce locally

From this directory with [uv](https://docs.astral.sh/uv/) and Python 3.12:

```sh
uv sync --frozen
uv run --frozen python pilot.py repeat.json
uv run --frozen python -m pytest -q
uv run --frozen ruff check .
```

Use a new output filename. The pilot writes one JSON document on success;
a failed check stops execution and can leave an empty file. The regression
test repeats only these same three starts in memory. No sibling checkout,
Git, rendering, or network access to the archive is needed. The recorded run
used `uv run --frozen python pilot.py results.json` with CPython 3.12.11,
MuJoCo 3.17.0 and NumPy 2.6.0 on macOS arm64. Physics can vary by platform;
do not assume bitwise equality across machines.

## What was checked

Each episode restores a fresh copy of the same start's full MuJoCo integration
state. REPLAY supplies archived actions. BASELINE invokes the original nominal
policy live. CANDIDATE builds a separate nominal script and changes only the
pickup X waypoints. The script is open loop, so its commands are computed
before stepping. X ramps smoothly from park to +1 mm during prepare and back
to nominal during transfer, reaching zero before lowering. Neither arm uses
replay states to steer the simulation.

`pilot.py` checks the restored state, finite traces, 4,001 state ticks and
800 command ticks. It checks all candidate commands against the planned X
profile and unchanged remaining axes. Both nominal paths matched the archived
commands, M/D, classifications and ordered events on all starts. Maximum errors
across the full traces were 0 m, 1.116 × 10⁻⁷ rad (rounded up) and 0 ticks,
within 10 µm, 0.0001 rad and one tick. Quaternion signs are equivalent.
The results include SHA-256 digests of the initial state, command arrays and
integration-state traces (NumPy C-order bytes). REPLAY and BASELINE state
hashes matched within each pair.

## Audit and paired comparison

Run `uv run --frozen python paired_metrics.py` for the [pilot-only paired
report](PAIRED-METRICS.md). A net change of zero hides one fix and one
regression. The proposed replacement rule would reject this change on S030
alone. No official decision or population estimate follows from these starts.

The [post-pilot audit](test_trace_audit.py) runs with pytest. It checks the
hashes of the nine reproduced action and state traces, then uses raw joint
positions and velocities to reconstruct parking and projected box extents.
It compares every inside/outside sample and both first qualifying times.
This is a separate outcome calculation on the same physics, not a second
simulator. Its exact hash check is stricter than the pilot replay tolerances
and may fail on other platforms.

## Where did the outcomes diverge?

This is a **post-pilot diagnostic**, not an additional endpoint in the pilot
protocol. [The six measurements](picks.csv) come from running both scripts
again and requiring the original action and integration-state hashes. At
1.2 s, just before issuing the first closing command, the block center in S030
was 7.878 mm left of the tool center in the baseline and 9.196 mm left in
the candidate. In S072 the separation fell from 8.817 mm to 7.794 mm.

The target shifted by 1 mm. The relative position didn't change by exactly
1 mm: the two runs can already have different block and gripper positions
during descent. At 2.4 s, before transfer, the block center in both misses
was still about 15 mm above the world origin, versus about 133 mm in all
four deliveries. Height at that instant is diagnostic, not the delivery rule.

```sh
uv run --frozen python inspect_picks.py
```

This diagnostic requires bitwise repeatability. A hash mismatch does not by
itself mean the pose or event tolerances in the pilot failed. The
[subsequent evaluation](EVALUATION.md) retained the original candidate.

## Sources

The scene, config and six files under `src/robot_lab/` are byte-for-byte copies
from `gw-robotlab-exp-001` commit `2fd8fc0d556e6811d02370a5a101ed78cfb90c19`.
The archive's own Git revision was null. The extraction checked each copy
against both the commit and the archive's frozen files and manifest hashes.
The local lock omits the upstream CLI and image dependencies.

[Fixture provenance](fixtures/pins.json) records source and archive hashes,
nominal outcomes, and ordered event types and ticks. Each compressed fixture
retains only the initial state and mask, tick schedules, nominal actions and
block poses. No frames or full archive are needed. For provenance only, the
one-time command below read the original `runs/exp001-v1` archive and created
`fixtures/` before the pilot. It refuses to replace an existing directory:

```sh
uv run --frozen python extract.py ../gw-robotlab-exp-001
```
