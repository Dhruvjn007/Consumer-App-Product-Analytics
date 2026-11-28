# CafeHub: Food-Ordering App Product Analytics

**Product analytics case study of a corporate-cafeteria food-ordering app: metric framework, funnel, cohort retention, an A/B test readout and a root cause analysis, built on PostgreSQL and Python.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-SQL-4169E1?logo=postgresql&logoColor=white)
![Tableau](https://img.shields.io/badge/Tableau-Public-E97627?logo=tableau&logoColor=white)
![Jupyter](https://img.shields.io/badge/Jupyter-notebooks-F37626?logo=jupyter&logoColor=white)

> **Synthetic data.** CafeHub is a fictional company. All clients, vendors, users, events and orders are simulated
> with a seeded Python generator ([`src/generate_data.py`](src/generate_data.py), `SEED = 42`) that adds realistic noise
> and a few planted patterns for the analysis to discover. No real company's data or branding is used.

---

## 1. Business context

CafeHub runs food ordering inside the office cafeterias of corporate clients. Employees open the app, browse the
vendors on their floor, order now or pre-order, and pick up at the counter. Lunch is the core use case.

This project answers the questions a product analyst at such a company would be asked:

1. **What should we measure?** A North Star, supporting metrics and guardrails.
2. **Where do users drop off** between opening the app and ordering, and what is the biggest fix worth?
3. **Who comes back,** and what early behaviour predicts retention?
4. **Should we ship "Pre-order for lunch"?** A full experiment readout.
5. **Why did orders fall ~15% in the week of 18 May?** A structured root cause analysis.

**Scale:** 8 clients · 12 cafeterias · 60 vendors · 600 menu items · 14,992 users · 1.2M events · 158k orders ·
25 weeks (5 Jan – 28 Jun 2026).

## 2. Executive summary

| # | Finding | Evidence |
|---|---|---|
| 1 | **The lunch rush is the biggest funnel leak.** Between 12:45 and 13:30, menu → cart conversion drops to **42.6% vs 68.4%** in the rest of lunch, because waits nearly double (**17.8 vs 9.3 min**). Fixing it is worth **~712 extra orders a week (+11.2%)**. | [Funnel](#5-funnel-insights) |
| 2 | **Aha moment: first order within 3 days.** These users have **53% / 50%** week-4 retention vs **32% / 31%** for slower starters; activation within 3 days gives **2.4× the odds** of week-4 retention, but only **50%** of signups get there. | [Retention](#6-retention-and-activation) |
| 3 | **First impressions stick.** A first order that waited **over 20 minutes** cuts week-4 retention to **35%** (vs 45%); **referral (43%)** and **cafeteria QR (40%)** users retain better than **HR-email** users (31%). | [Retention](#6-retention-and-activation) |
| 4 | **Ship "Pre-order for lunch".** Lunch conversion **+3.4 pp (+8.4%, 95% CI +2.3 to +4.5 pp)**, lunch wait **−30%**, AOV flat. Cancellations rise **+2.1 pp**, but completed orders still grow **+6.0%** net. | [A/B test](#7-ab-test-pre-order-for-lunch) |
| 5 | **The May order drop was an iOS bug.** Orders fell **16.9%** WoW because iOS **4.2.0** broke UPI: **87.6%** of UPI payments failed vs 3.4% elsewhere. iOS + UPI explains **80%** of the drop; ~**1,093 orders (₹2.79 lakh GMV)** were lost. | [RCA](#8-root-cause-analysis-the-may-order-drop) |
| 6 | **Web checkout underperforms.** Checkout → order is **87.4%** on web vs **~93%** on the apps; every earlier step is equal, so the gap is in web payment UX. | [Funnel](#5-funnel-insights) |

## 3. Dataset and schema

```mermaid
erDiagram
    clients ||--o{ cafeterias : has
    clients ||--o{ users : employs
    cafeterias ||--o{ vendors : hosts
    cafeterias ||--o{ users : "home cafeteria"
    vendors ||--o{ menu_items : sells
    users ||--o{ events : generates
    users ||--o{ orders : places
    vendors ||--o{ orders : fulfils
    orders ||--|{ order_items : contains
    menu_items ||--o{ order_items : "ordered as"
    users ||--o{ experiment_assignments : "assigned to"

    users { int user_id PK
            timestamptz signup_ts
            text platform
            text acquisition_channel }
    events { bigint event_id PK
             bigint session_id
             timestamptz event_ts
             text event_name
             text app_version
             text meal_slot }
    orders { bigint order_id PK
             timestamptz placed_ts
             text meal_slot
             text order_type
             numeric net_amount
             text payment_method
             text status
             numeric wait_time_min
             smallint rating }
```

| Table | Rows | Table | Rows |
|---|---:|---|---:|
| clients | 8 | users | 14,992 |
| cafeterias | 12 | events | 1,196,258 |
| vendors | 60 | orders | 158,415 |
| menu_items | 600 | order_items | 248,765 |
| experiment_assignments | 3,990 | | |

**Data quality** ([report](reports/data_quality_summary.md)): 43 automated checks (PK uniqueness, FK orphans, nulls,
orders before signup, amount reconciliation, one variant per user), **0 failures**. 2,983 duplicated events (0.25%,
SDK retries) are removed in the `events_clean` view that every analysis uses. Funnel steps are built in a `sessions`
view with strict event ordering.

## 4. Metric framework

**North Star: Weekly Ordering Users (WOU)**, the distinct users with at least one completed order in a week. CafeHub's
promise to clients is "employees fed without queueing", so the number of people actually served each week is the best
single measure of delivered value. It grows with new clients *and* retention, and unlike orders per active user it cannot
rise just because casual users leave.

![Weekly KPIs](reports/figures/01_weekly_kpis.png)

| Supporting | Value | Guardrail | Value |
|---|---|---|---|
| Session conversion | 43.7% | Cancellation rate | 3.1% |
| Orders per ordering user / week | 2.03 | Payment failure rate | 3.9% |
| AOV | ₹258 | Wait time p90 | 18.0 min |
| GMV (25 weeks) | ₹3.80 crore | Ratings under 3 stars | 1.7% |
| Repeat-order rate | 85.7% | | |
| Stickiness (weekday DAU / MAU) | 33% (40% in June) | | |
| Lunch share of orders | 57.5% | | |

Full definitions, formulas, SQL and a metric tree: [`reports/metric_framework.md`](reports/metric_framework.md).

## 5. Funnel insights

![Funnel](reports/figures/02_funnel_overall.png)

* **44.2%** of sessions end in an order. The largest step loss is **menu → cart (38.7% drop off)**.
* The leak is concentrated in the **lunch rush**: menu → cart is **42.6%** from 12:45 to 13:30 vs **68.4%** in the rest
  of lunch. All other steps are identical in and out of the rush.
* The cause is **wait time**: order-now lunch orders wait **17.8 min** in the rush vs **9.3 min** outside it, and **35%**
  of rush orders wait over 20 minutes. Users see the wait and leave.
* **Web** checkout → order is **87.4%** vs **92.9% (Android)** and **93.2% (iOS)**.
* New vs returning users and the 8 clients convert within ~1–2 points of each other: no other leak.

![Lunch rush](reports/figures/02_lunch_rush.png)

**Opportunity:** bringing rush-hour menu → cart up to the non-rush rate would add **~712 orders a week (+11.2%)**.
This is the case for the pre-order experiment below.

## 6. Retention and activation

![Cohort heatmap](reports/figures/03_cohort_heatmap.png)

* Average retention: **54%** order again in week 1, **36%** in week 4, **20%** in week 12. Cohorts look alike, so
  retention is stable over the half-year.
* **Aha moment:** users whose first order comes within 3 days of signup retain much better.

![Activation](reports/figures/03_activation.png)

* **First-order experience:** a first wait over 20 min → **35%** week-4 retention vs **45%** for ≤ 10 min.
* **Channel quality:** referral **43%**, cafeteria QR **40%**, organic **34%**, HR onboarding email **31%**.
* **Logistic regression** (n = 11,283, all factors together): activated within 3 days **2.4×** odds of week-4
  retention; first wait over 20 min **0.63×**; referral **1.86×** and cafeteria QR **1.65×** vs HR email.

![Retention curves](reports/figures/03_retention_curves.png)

## 7. A/B test: Pre-order for lunch

**Hypothesis:** letting users schedule a lunch pickup slot in advance removes the rush-hour wait and raises lunch
conversion. 50/50 user split, 6 Apr – 3 May 2026. SRM check passed (2,011 vs 1,979 users, p = 0.61). Required sample:
9,535 lunch sessions per arm for a 2-pp MDE; we had ~16,000 per arm.

| Metric | Control | Treatment | Change | 95% CI | p |
|---|---|---|---|---|---|
| **Lunch session conversion** | 40.7% | 44.1% | **+3.4 pp (+8.4%)** | +2.3 to +4.5 pp | < 0.001 |
| Lunch wait time | 12.2 min | 8.5 min | **−30%** | bootstrap −3.9 to −3.4 min | < 0.001 |
| AOV | ₹258 | ₹254 | −1.7% | includes 0 | 0.16 |
| Cancellation rate (guardrail) | 2.7% | 4.8% | **+2.1 pp** | +1.4 to +2.7 pp | < 0.001 |
| Payment failure rate (guardrail) | 3.4% | 3.0% | −0.4 pp | | 0.15 |
| Completed lunch orders per session (net) | | | **+2.4 pp (+6.0%)** | +1.3 to +3.5 pp | < 0.001 |

![A/B results](reports/figures/04_ab_results.png)

The lift is largest in week 1 (**+4.9 pp**, novelty) and settles around +2 to +3.5 pp.

**Decision: SHIP**, with a follow-up test of pickup reminders and one-tap reschedule to bring the pre-order
cancellation rate (6.8% vs 3.2% for order-now) down. Full readout: [`reports/experiment_readout.md`](reports/experiment_readout.md).

## 8. Root cause analysis: the May order drop

**"Completed orders fell ~15% week over week in the week of 18 May. Why?"**

```
Completed orders −16.9% WoW (6,617 → 5,497)
├── Real?           yes: events/sessions normal, no holiday, every weekday down
├── External?       no: all 8 clients and 5 cities down together
├── Which factor?   conversion (97% of the drop); active users −0.5%
├── Which segment?  iOS + UPI −67% = 80% of the drop  →  app_version 4.2.0
├── Funnel step?    checkout → order on iOS 92.7% → 56.4%; payment_failed spike
├── Red herring     vendor offboarded at cafeteria 3: ≤ 2.8% of the drop
└── Impact          ~1,093 orders, ≈ ₹2.79 lakh GMV; recovery after 4.2.1 (25 May)
```

![iOS payment failures](reports/figures/05_ios_payment_failures.png)

Full write-up: [`reports/rca_order_drop.md`](reports/rca_order_drop.md).

## 9. Recommendations

| Priority | Recommendation | Expected impact |
|---|---|---|
| 1 | **Ship pre-order for lunch** to all users | +3.4 pp lunch conversion, −30% lunch wait; +6.0% completed lunch orders net of cancellations |
| 2 | **Payment health alerts** by platform × app version × payment method, plus **staged rollouts** gated on payment success | Would have contained a ~1,093-order, ₹2.79 lakh incident to hours and a small % of users |
| 3 | **Activation push:** get new users to a first order within 3 days (day-1 nudge, first-order offer) | Activated users retain at 50–53% in week 4 vs 31–32% for slower starters; only 50% activate today (validate the causal effect with an onboarding experiment) |
| 4 | **Protect the first order** from rush waits (suggest a pre-order slot or off-peak time) | First wait > 20 min costs ~10 pp of week-4 retention |
| 5 | **Pre-order reminders + reschedule** (follow-up experiment) | Pre-order cancellations are 6.8% vs 3.2%; closing half that gap would cut the treatment's +2.1-pp cancellation increase roughly in half |
| 6 | **Rebalance acquisition** toward cafeteria QR codes and referrals | 40–43% week-4 retention vs 31% for HR emails |
| 7 | **Fix web checkout** (payment step UX audit) | Closing the 5.5-pp gap to the apps on web traffic |

## 10. Dashboard

**Tableau dashboard coming soon.** The five dashboard-ready extracts are in [`data/tableau/`](data/tableau/) and the
step-by-step build guide (sheets, calculated fields, filters, colours) is in
[`dashboard/tableau_build_guide.md`](dashboard/tableau_build_guide.md).

## 11. Repository structure and how to reproduce

```
├── run_all.py                  one command: generate → load → DQ → tests → notebooks → extracts
├── src/
│   ├── config.py               dates, seed, scale knobs, DB connection from .env
│   ├── generate_data.py        synthetic data generator (planted patterns documented inside)
│   ├── load_to_postgres.py     schema + COPY bulk load + views
│   ├── data_quality_checks.py  43 checks → reports/data_quality_summary.md
│   ├── stats_utils.py          z-test, Welch t-test, bootstrap CI, SRM, sample size
│   ├── export_tableau_extracts.py
│   ├── db.py · plot_style.py · results.py
├── sql/                        00_schema · 00b_indexes_views · 01 metrics · 02 funnel · 03 retention · 04 A/B · 05 RCA
├── notebooks/                  01–05, committed with outputs
├── reports/                    metric framework, experiment readout, RCA, DQ summary, key_numbers.json, figures/
├── dashboard/                  Tableau build guide
├── data/raw/                   generated CSVs (large ones gzipped)
├── data/tableau/               dashboard extracts
└── tests/                      pytest checks of stats_utils against scipy/statsmodels
```

Every number in this README comes from an executed query or notebook; the headline values are written to
[`reports/key_numbers.json`](reports/key_numbers.json) by the notebooks.

**Reproduce:**

1. Install **PostgreSQL** (14+) and make sure it is running.
2. Copy `.env.example` to `.env` and fill in your connection details (the `cafehub` database is created automatically).
3. Install Python 3.11+ dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Run everything:
   ```bash
   python run_all.py                 # or: python run_all.py --skip-generate
   ```

## 12. Skills demonstrated

Product analytics · North Star and metric trees · guardrail metrics · funnel analysis · conversion optimisation ·
opportunity sizing · cohort retention · activation / aha-moment analysis · churn · logistic regression (odds ratios) ·
A/B testing · power analysis and sample size · SRM check · two-proportion z-test · Welch t-test · bootstrap confidence
intervals · novelty effects · multiple-comparison correction · root cause analysis · metric decomposition · issue trees ·
PostgreSQL (CTEs, window functions, `FILTER`, `DISTINCT ON`, `generate_series`, `LATERAL`, materialized views) ·
data modelling · data quality checks · Python (pandas, NumPy, SciPy, statsmodels, matplotlib) · Jupyter · Tableau ·
stakeholder-ready reporting.
