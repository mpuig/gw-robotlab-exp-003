# EXP-003 v1 · One millimeter, 21 changed outcomes

December 30, 2026 · MuJoCo 3.17.0 · Simulation only

**Decision: do not replace the baseline.** On 400 previously unseen lateral starts, a fixed +1 mm correction recovered ten deliveries and lost eleven. That is one fewer delivery overall, but 21 starts (5.25%) changed outcome. The [rule](../../EVALUATION.md) disallows even one regression. The known loss at S030 already ruled out this controller before the larger comparison. The new evidence measures where and how often the trade-off occurred.

## Paired delivery results

| Starts | Valid / planned | Baseline | +1 mm | Both | Fixed | Lost | Neither | Change (percentage points) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Known incidents | 3 / 3 | 2 (66.67%) | 2 (66.67%) | 1 | 1 | 1 | 0 | 0 |
| Local perturbations | 30 / 30 | 18 (60%) | 20 (66.67%) | 11 | 9 | 7 | 3 | +6.67 |
| Held out | 400 / 400 | 170 (42.50%) | 169 (42.25%) | 159 | 10 | 11 | 220 | −0.25 |

Both controllers completed every motion at 6.118 s. There were no invalid pairs or motion timeouts. The delivery timeouts (baseline / candidate) were 1 / 1, 12 / 10 and 230 / 231 respectively. A miss means no qualifying delivery by 8 s. A verified delivery required all eight corners of the block inside the bin for a continuous second, with a 0.1 mm allowance. Completing the motion does not imply delivery.

![Two details of the held-out set. Orange bands mark losses at negative X and gains at positive X.](edges.svg)

**Figure 1.** Each column represents one 0.1 mm stratum, with the marker centered in the stratum for legibility. The [CSV](pairs.csv) records actual sampled offsets. These two windows show 40 of 400 starts and contain all 21 changes. They were chosen after the audit to illustrate the differences, not to compute the rates.

The losses were H116–H126 (−8.441 to −7.473 mm) and the gains H286–H295 (+8.591 to +9.430 mm). These are the extrema of observed changes, **not** exact transition thresholds. Moving the target right reduces the initial separation on the right and increases it on the left. The sampled results are consistent with shifting the region of successful picks, not expanding it. Contact during descent can move both the fingers and the block; the target shift is not a measurement of their relative displacement.

## Why the local comparison looks better

The local suite contains two neighborhoods on the positive side and one on the negative side. Each has ten starts, with the anchor itself excluded. Their counts describe sensitivity, not expected production yield.

| Anchor | Both | Fixed | Lost | Neither | Signed perturbations that changed delivery (mm) |
| --- | ---: | ---: | ---: | ---: | --- |
| S030 | 1 | 0 | 7 | 2 | Lost at ±0.05, ±0.10, ±0.25, +0.50 |
| S071 | 8 | 2 | 0 | 0 | Fixed at +0.50, +1.00 |
| S072 | 2 | 7 | 0 | 1 | Fixed at ±0.05, ±0.10, ±0.25, +0.50 |

On the known starts, S030 regressed, S071 stayed successful, and S072 was fixed. The full-range suite instead sampled once in each equal-width stratum of [−20, +20) mm, excluding all 100 EXP-001 offsets and all local cases. No redraws were needed. These sets have different selection rules and are not pooled. This single sample does not establish that the candidate's underlying success probability is lower. A different distribution of incoming parts could change the aggregate comparison.

## Paired time and verification

Only compare delivery times when both runs delivered. Candidate minus baseline was zero for the single shared known delivery. In the local suite, 3 were 2 ms earlier, 5 tied and 3 were 2 ms later. In the held-out suite, 29 were 2 ms earlier, 96 tied and 34 were 2 ms later. All three medians were zero. The largest absolute change was one physics tick. Motion time differences were zero for all pairs.

Three additional recorded-action replays and all three fresh baseline runs matched the original incident traces within tolerance. No divergent tick was found. Peak position difference was 0 m, peak angular difference about 1.12 × 10⁻⁷ rad and peak event shift zero ticks. Neither compared controller read archived actions to decide what to do. Both are open-loop scripts; neither uses the offset as feedback.

The independent [trace check](../../trace_check.py) inspected all 869 episodes (866 policy runs plus 3 replays), including applied commands, geometry, contact, dwell windows and the event sequence. The five-worker run took about 35.3 s of wall time, including capture, compression and per-episode checks. See [run metadata](run.json) and [per-episode timings](timings.csv). This is not a speed benchmark. A separate clean copy on the same Mac with four workers reproduced the paired CSV byte for byte, including all action and state hashes, and the same audit metrics and decision.

[Audit and signed offsets](audit.json) · [Input lock](../../freeze/inputs.json) · [Roster seal](../../freeze/seal.json) · [Reproduction instructions](../../README.md)

The seed and roster are now visible. These starts must not be reused as unseen evidence for a revised controller. No hardware, sensor noise, other objects, or alternative engine versions were tested here.
