# Root cause analysis: the order drop in the week of 18 May 2026

> **Summary:** completed orders fell **16.9% week over week** (6,617 → 5,497). The cause is **iOS app version 4.2.0**,
> released on 18 May, which broke **UPI payments**: 87.6% of UPI payment attempts on 4.2.0 failed, vs 3.4% for every
> other platform/version/payment combination. iOS + UPI explains **80%** of the drop. Version 4.2.1 fixed it on 25 May.
> Roughly **1,093 orders (≈ ₹2.79 lakh GMV)** were lost. A vendor offboarded the same week is a red herring (≤ 2.8% of the drop).

Full analysis: [`notebooks/05_rca_order_drop.ipynb`](../notebooks/05_rca_order_drop.ipynb) ·
SQL: [`sql/05_root_cause_analysis.sql`](../sql/05_root_cause_analysis.sql) · All data is synthetic.

## Issue tree

```mermaid
graph TD
    Q["Completed orders −16.9% WoW<br/>week of 18 May"]
    Q --> R{"1. Is it real?"}
    R -->|"events and sessions normal,<br/>no holiday, every weekday down"| E{"2. External or internal?"}
    E -->|"all 8 clients and 5 cities down<br/>→ not WFH / local holiday"| D{"3. Which factor moved?"}
    D -->|"active users −0.5%<br/>conversion explains 97%"| S{"4. Which segment?"}
    S -->|"iOS + UPI −67%<br/>= 80% of the drop"| V["app_version 4.2.0<br/>UPI failure rate 87.6%"]
    V --> F["5. Funnel: checkout → order collapses<br/>payment_failed spike, iOS only"]
    S -.->|"red herring"| H["Vendor offboarded at cafeteria 3<br/>31 orders/week ≤ 2.8% of drop"]
```

## Evidence

| Step | Test | Finding |
|---|---|---|
| 1. Is it real? | Daily events, sessions, null fields; holidays; same weekday vs prior 4 weeks | No logging gap or missing fields; no holiday; Mon–Fri each 7–18% below their 4-week average |
| 2. External? | WoW change by client and city | All 8 clients fell (−12% to −23%), so it is not one client's WFH or a local holiday |
| 3. Decompose | orders = active users × sessions/user × conversion | Active users −0.5%; conversion explains **97%** of the drop |
| 4. Segment | platform → app_version → payment method | iOS + UPI −67% (900 orders, 80% of the drop); Android −2.8%, web −3.5% |
| 5. Funnel | step conversion by platform; `payment_failed` events | iOS checkout → order fell from 92.7% to 56.4%; all earlier steps unchanged; `payment_failed` events spike on iOS only |
| 6. Red herring | orders at the offboarded vendor | Snack counter at cafeteria 3: 31 orders the week before, at most 2.8% of the drop |
| 7. Impact | iOS + UPI orders vs the 4-week baseline | ~1,093 lost orders, ≈ ₹2.79 lakh GMV over 2 weeks; orders +13.2% the week after 4.2.1 |

![iOS payment failures](figures/05_ios_payment_failures.png)

![Segment contribution](figures/05_segment_contribution.png)

## Why recovery was gradual

4.2.1 shipped on 25 May, but users update at different speeds, so some iOS users stayed on 4.2.0 for several more days
and kept failing. Recovery tracked the 4.2.1 adoption curve rather than the release date.

## Recommendations

1. **Payment health alerting:** monitor payment success rate by platform × app version × payment method every
   15 minutes, and page on-call when any cell drops below its 7-day baseline. This incident would have fired within
   hours instead of being found in the weekly review.
2. **Staged rollouts:** release iOS/Android builds to 1% → 10% → 50% → 100% of users, with payment success rate as an
   automatic gate. A 1% rollout would have limited the damage to a few orders.
3. **Automatic payment fallback:** after a UPI failure, immediately offer wallet / meal card / card in the same checkout,
   so a broken method does not lose the order.
4. **Force-update prompt** for known-bad versions, to speed up recovery once a fix exists.
5. **Payment test suite** that covers every payment method on real devices before each release.
