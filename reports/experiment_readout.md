# Experiment readout: Pre-order for lunch (`exp_preorder_lunch`)

> **Decision: SHIP to all users.** Lunch conversion **+3.4 pp (+8.4%)**, lunch wait **−30%**, AOV flat.
> The cost is a **+2.1 pp rise in cancellations**, but completed lunch orders still grow **+2.4 pp (+6.0%)** after
> cancellations. Ship with a follow-up test that cuts pre-order cancellations.

Full analysis: [`notebooks/04_ab_test_preorder.ipynb`](../notebooks/04_ab_test_preorder.ipynb) ·
SQL: [`sql/04_ab_test.sql`](../sql/04_ab_test.sql) · All data is synthetic.

![A/B test results](figures/04_ab_results.png)

## Why we ran it

The funnel analysis showed that during the 12:45–13:30 lunch rush, menu → cart conversion drops to 42.6%
(vs 68.4% in the rest of lunch) because waits nearly double. **Hypothesis:** letting users schedule a lunch
order for a pickup slot in advance removes the wait at the moment of decision, so more lunch sessions end in an order.

## Design

| | |
|---|---|
| Dates | 6 Apr – 3 May 2026 (4 full weeks) |
| Split | 50/50 at user level; assigned at the first session in the window; users who signed up before 6 Apr |
| Primary metric | Lunch session conversion (lunch sessions with an order ÷ lunch sessions) |
| Secondary | Lunch orders per user, wait time, AOV |
| Guardrails | Cancellation rate, payment failure rate, rating |
| Power | Baseline 40.6% (pre-period), MDE +2 pp, α = 0.05, power = 0.8 → **9,535 lunch sessions per arm** needed; ~16,000 per arm expected, so 4 weeks was enough |
| SRM check | 2,011 control vs 1,979 treatment users, χ² = 0.26, **p = 0.61 → no SRM** |

## Results

| Metric | Control | Treatment | Change | 95% CI | p-value |
|---|---|---|---|---|---|
| **Lunch session conversion** (primary) | 40.7% | 44.1% | **+3.4 pp (+8.4%)** | +2.3 to +4.5 pp | < 0.001 |
| Per-user lunch conversion (robustness) | | | +2.3 pp | | 0.001 |
| Lunch orders per user | 3.36 | 3.63 | +8.2% | | < 0.001 |
| Lunch wait time (min) | 12.2 | 8.5 | **−30%** | bootstrap −3.9 to −3.4 min | < 0.001 |
| AOV (₹) | 258 | 254 | −1.7% | bootstrap −10.1 to +1.7 | 0.16 (n.s.) |
| **Cancellation rate** (guardrail) | 2.7% | 4.8% | **+2.1 pp** | +1.4 to +2.7 pp | < 0.001 |
| Payment failure rate (guardrail) | 3.4% | 3.0% | −0.4 pp | | 0.15 (n.s.) |
| Rating (guardrail) | 4.24 | 4.44 | +0.20 | | < 0.001 |
| Completed lunch orders per session (net) | | | **+2.4 pp (+6.0%)** | +1.3 to +3.5 pp | < 0.001 |

**Novelty:** the lift is largest in week 1 (+4.9 pp) and settles to roughly +2 to +3.5 pp in weeks 2–4.
Plan on a long-run effect of about +3 pp, not the week-1 number.

**Segments:** every platform, client and rush/non-rush segment moves in the same direction. With 12 segment tests,
some "significant" results are expected by chance, so segments are read as direction checks only (Bonferroni-adjusted
p-values are in the notebook).

## The trade-off: cancellations

Pre-orders cancel at **6.8%** vs **3.2%** for order-now orders in the treatment group. People book a slot, then their
meeting overruns or plans change. This matters because a cancelled pre-order may mean food already prepared and wasted
for the vendor. It does not outweigh the gain (the net completed-order lift is positive and significant), but it should
be reduced.

## Recommendation and next steps

1. **Ship pre-order for lunch to 100% of users** and monitor the cancellation rate weekly by cafeteria.
2. **Follow-up experiment:** a pickup reminder push notification 15 minutes before the slot plus a one-tap
   "reschedule" option. Primary metric: pre-order cancellation rate. Guardrail: lunch conversion.
3. **Vendor policy:** start preparing pre-orders only a few minutes before the slot, to limit waste from cancellations.
4. Consider extending pre-order to breakfast, where the funnel is healthy, only after the cancellation fix lands.
