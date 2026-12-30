# EXP-003 | DEVELOPMENT pilot | plan 1

Recorded before running this pilot. The EXP-001 nominal outcomes are already known.
Use only exp001-v1 S030, S071, S072, in that order. No sampling, neighborhoods,
held-out evaluation, alternative shifts, tuning, or selection. This is a paired
mechanics check, not an estimate of performance or a publication result.

For each start restore the archived mjSTATE_INTEGRATION snapshot separately
for each of three episodes. No new settling. Run the frozen EXP-001 scene,
nominal settings, 2 ms physics, 10 ms commands, ten phases, and original M/D
judge through tick 4000 (8 s), without rendering or early stopping.

1. REPLAY: drive the simulation from the 800 saved nominal commands, not the policy.
2. BASELINE: run the unmodified nominal Scripted policy from scratch.
3. CANDIDATE: generate fresh open-loop commands with the same nominal Scripted
   interpolation. Add exactly +0.001 m to X at waypoints 1–4 only. Start at
   park, ease in during prepare (0–0.4 s), hold through descend, close and lift,
   ease back to nominal during transfer (2.4–3.6 s), and remain nominal through
   drop, return and hold. No changes to other axes, opening, timing or judge.

Require matching input hashes and physics version, exact tick schedules and
restored states, finite traces and exact nominal commands. For REPLAY and
BASELINE compare all 4,001 block poses with the archive: maximum Euclidean
error ≤ 10 µm and sign-invariant quaternion angle ≤ 0.0001 rad. Require the
same ordered event types and count within one physics tick, exact M, D and
classification. Stop on failed verification. Check candidate commands against
the planned profile and baseline. Record hashes, errors, M (motion completion),
D (verified delivery), first completion times and classifications per arm.
Report both gains and losses without changing the candidate.
