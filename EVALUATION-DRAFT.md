# EXP-003: does a recovered pick cost another delivery?

**Historical draft, superseded by the [frozen evaluation](EVALUATION.md).** Written after the three-start pilot, before generating new cases. The public [experiment outline](https://gravityworks.cc/lab/003-failure-replay/) describes the question. [PROTOCOL.md](PROTOCOL.md) applies only to the pilot.

## Decision before running

Compare the original nominal script with the pilot’s fixed +1 mm pickup target. No tuning or alternative shifts. Keep the same block, scene, time step, constraints, settle procedure, observation interface, action schedule, and independent completion and delivery checks. Do not use the actual offset in either policy. Both policies generate their own commands. Recorded commands are used only to check the original incidents.

The outcome is paired delivery. Count a fix only where the baseline missed and the candidate delivered. Count the reverse transition as a regression. For a strict replacement gate, require at least one fix, no lost deliveries, no lost motion completions, and no invalid or unverifiable cases across the required suites. **The known S030 regression already rules out this candidate under that gate.** The purpose of a wider test would be to measure the extent of the trade-off, not to reopen the gate.

## Keep three sets separate

1. **Known incidents.** The three pilot starts check the pipeline, including open-loop replay from the original EXP-001 archive. Retain each failure to reproduce and its first divergent tick. Never treat any of the 100 published EXP-001 offsets as unseen.
2. **Local sensitivity.** Around each pilot offset, add and subtract 0.05, 0.10, 0.25, 0.50, and 1.00 mm (30 paired starts). Report by anchor and signed perturbation, with actual settled positions. These deliberately concentrated cases do not estimate the full-range delivery rate.
3. **Held-out comparison.** Propose 400 strata of equal width across [−20, +20) mm, one uniform draw per stratum. Use a new, independently chosen seed assigned after both policies, suite construction code, and metrics are locked. Exclude exact duplicates of previously used starts, including local cases, at the stored precision. Redraw within the same stratum and log any exclusions. Hash the suite before executing either arm and release the seed with the final report. This tests unseen positions in the same scene, not unseen objects, dynamics, or hardware.

## Freeze and audit

- Before generating any new offsets, review this draft and lock a versioned protocol, generator, policy sources, judge, scene, configuration, environment, pilot provenance, and output schema. Before simulation, freeze the generated case lists. Refuse changed inputs or existing output paths.
- Settle each new case once, save the integration state, and restore separate copies for both arms. Alternate execution order by case index. Record action and state traces, events, unrounded offsets, initial state hashes, and actual clocks. Audit from the archived geometry, not from the supervisor’s claims.
- A valid 8 s run with no verified delivery is a miss. A numerical fault, incomplete trace, or replay mismatch is not a miss. Keep the case and reason, report incomplete pairs separately, and block a clean verdict. Do not rerun selectively or replace cases. Timeouts and failures to finish motion must be visible even if delivery succeeded.
- For each set, report both delivered, fixed, regressed, and neither; absolute counts, denominator, and net change `(fixed − regressed) / valid pairs`. Show signed offsets for all transitions. Report paired simulated delivery-time differences only where both delivered, and paired motion-time differences only where both finished. Record wall time separately. Do not pool the three sets.
- After any held-out result has been examined, a revised controller requires a new future holdout. Retain the old comparison as development evidence.
