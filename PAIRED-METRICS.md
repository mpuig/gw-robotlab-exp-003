# EXP-003 paired metrics — pilot interface

The [completed evaluation](evidence/v1/report.md) now uses these functions on audited archives. Running this module by itself still reports only the earlier pilot.

[paired_metrics.py](paired_metrics.py) checks the arithmetic proposed in
[EVALUATION-DRAFT.md](EVALUATION-DRAFT.md). It does not change the
[pilot protocol](PROTOCOL.md), freeze an evaluation, or run a controller.

## Read the development pilot

From this directory with the existing Python 3.12 environment:

```sh
.venv/bin/python -B paired_metrics.py
.venv/bin/python -B -m pytest -p no:cacheprovider -q test_paired_metrics.py
.venv/bin/ruff check --no-cache .
```

The first command prints JSON to stdout. Its only data source is the adjacent
[results.json](results.json), with the expected IDs S030, S071 and S072. The
unit tests use synthetic outcome dictionaries in memory, not simulation inputs.

### Pilot-only report

All three known pairs were valid; none were invalid. Differences are candidate
minus baseline in simulated seconds. A dash means the pair is ineligible, not zero.

| ID | Offset (mm) | Delivery | Motion | Delivery difference (s) | Motion difference (s) |
| --- | ---: | --- | --- | ---: | ---: |
| S030 | −8.173614649 | regressed | both | — | 0 |
| S071 | +8.144516021 | both | both | 0 | 0 |
| S072 | +8.794128137 | fixed | both | — | 0 |

| Endpoint | Both | Fixed | Regressed | Neither | Baseline | Candidate | Net change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Delivery | 1 | 1 | 1 | 0 | 2/3 | 2/3 | 0 |
| Motion | 3 | 0 | 0 | 0 | 3/3 | 3/3 | 0 |

**S030 alone rules out replacement under the draft gate.** Recovering S072
cannot cancel that loss. The report also flags the local and held-out suites
as absent, not as zero successes. These known incidents do not estimate a
population rate. No new positions are needed to read this report.

## Interpreting the in-memory functions

- `summarize(suite, expected_ids, starts)` takes one suite (`known`, `local`
  or `held_out`), an independent roster of unique IDs, and a mapping from ID
  to outcome record. Duplicate roster IDs and unexpected records are input
  errors. Missing records remain in `invalid_pairs` by ID with a reason.
- Each record needs a finite signed `offset_mm` and `BASELINE` and `CANDIDATE`
  dictionaries. Each arm needs `trace_verified: true`, Boolean `M` (motion)
  and `D` (delivery), and `motion_s` and `delivery_s`. A true flag requires
  a finite time in [0, 8] seconds; a false flag requires null. A verified
  full-duration timeout is a valid negative for that endpoint. The two
  transitions remain separate even if an arm delivers without finishing motion.
- For `known`, `REPLAY` must also have a verified trace. `REPLAY` and `BASELINE`
  must each have `archive_check.verified: true` and agree on M, D and
  classification. Replay is not an extra observation. Use `invalid_reason`
  on the pair or arm for upstream faults such as a numerical failure. The
  first detected problem excludes the entire pair from both endpoints;
  it is never counted as a miss.
- For each endpoint, `both`, `fixed`, `regressed`, `neither` mean yes/yes,
  no/yes, yes/no, no/no in baseline/candidate order. Arm rates divide success
  counts by valid pairs. Net change is `(fixed − regressed) / valid_pairs`.
  Rates and net change are null with no valid pairs. `paired_differences_s`
  contains only `both` IDs for that endpoint. Join transitions to `offsets_mm`
  by ID; differences are not wall times.
- `strict_gate(reports)` takes summaries keyed by suite. All three must be
  present and nonempty, with at least one delivery fix overall, no delivery
  or motion regression anywhere, and no invalid pairs. It never pools rates.

## Limits

These functions trust the supplied roster, verification flags and outcome
measurements. They do not establish roster completeness independently, verify
hashes, inspect traces, validate timing against physics ticks, or recover a
first divergent tick. They neither generate nor load new suites, check sampling
or exclusions, measure settled positions or wall time, nor define a frozen
schema. A passing synthetic gate tests logic only; it is not an official verdict.
