# CafeHub metric framework

CafeHub is a fictional app where employees of corporate clients pre-order or order food from vendors in their
office cafeteria and pick it up at the counter. All data is synthetic. SQL for every metric is in
[`sql/01_metric_definitions.sql`](../sql/01_metric_definitions.sql) and the values are computed in
[`notebooks/01_metrics_overview.ipynb`](../notebooks/01_metrics_overview.ipynb).

## North Star: Weekly Ordering Users (WOU)

**Definition:** distinct users with at least one **completed** order in a Monday–Sunday week.

**Why this and not "orders per active user"?**

* CafeHub's promise to a client is *"your employees get fed without queueing"*. The number of people who
  actually get a meal through the app each week is the most direct measure of that value.
* It moves with both levers the business controls: **new clients/employees** (breadth) and **retention** (habit).
* It is hard to game. Orders per active user can rise just because casual users churn, and GMV can rise through
  price increases while fewer people are served.
* Frequency and value are still tracked as supporting metrics (orders per user, AOV, GMV), so nothing is lost.

## Metric tree

```mermaid
graph TD
    NS["North Star<br/>Weekly Ordering Users"]
    NS --> REACH["Reach<br/>WAU, new signups, clients onboarded"]
    NS --> CONV["Conversion<br/>session → order rate"]
    NS --> HABIT["Habit<br/>retention, stickiness, repeat rate"]
    CONV --> F1["menu → cart<br/>(rush-hour wait!)"]
    CONV --> F2["checkout → order<br/>(payments, web UX)"]
    HABIT --> A1["Activation<br/>first order ≤ 3 days"]
    HABIT --> A2["First-order experience<br/>wait time"]
    NS -.-> VALUE["Value per user<br/>orders/user/week, AOV, GMV"]
    NS -.-> G["Guardrails<br/>cancellations, payment failures,<br/>p90 wait, ratings < 3"]
```

## Metric definitions

Values are for the full period (5 Jan – 28 Jun 2026) unless noted.

| Type | Metric | Definition / formula | Why it matters | Good direction | Value |
|---|---|---|---|---|---|
| **North Star** | Weekly ordering users | `COUNT(DISTINCT user_id)` of completed orders per week | People actually served by CafeHub | ↑ | 2,854 (last week); peak 3,375 |
| Supporting | DAU / WAU / MAU | distinct users with ≥ 1 session per day / week / month | Reach and engagement | ↑ | WAU 3,568 (last week) |
| Supporting | Stickiness | avg weekday DAU ÷ MAU | How habitual the app is | ↑ | 33% avg, 40% in June |
| Supporting | Session conversion rate | sessions with `order_placed` ÷ sessions | Product friction | ↑ | 43.7% |
| Supporting | Orders per user per week | completed orders ÷ ordering users, averaged over weeks | Frequency | ↑ | 2.03 |
| Supporting | AOV | `AVG(net_amount)` of completed orders | Value per order | stable / ↑ | ₹257.9 |
| Supporting | GMV | `SUM(net_amount)` of completed orders | Business scale | ↑ | ₹3.80 crore |
| Supporting | Repeat-order rate | ordering users with ≥ 2 completed orders ÷ ordering users | Early habit | ↑ | 85.7% |
| Supporting | Pre-order share | completed `pre_order` orders ÷ completed orders | Adoption of pre-order (only live during the test) | ↑ | 2.1% |
| Supporting | Average wait time | `AVG(wait_time_min)` of completed orders | Core experience | ↓ | 9.7 min |
| Supporting | Average rating | `AVG(rating)` where rated | Satisfaction | ↑ | 4.39 |
| Supporting | Week-4 retention | users with a completed order in days 28–34 after signup ÷ users | Long-term value | ↑ | 36.3% |
| **Guardrail** | Cancellation rate | cancelled ÷ (completed + cancelled) | Wasted food, vendor trust | ↓ | 3.1% |
| **Guardrail** | Payment failure rate | `payment_failed` orders ÷ payment attempts | Revenue leak, broken trust | ↓ | 3.9% |
| **Guardrail** | Wait time p90 | 90th percentile of `wait_time_min` | Worst-case experience | ↓ | 18.0 min |
| **Guardrail** | Rating < 3 rate | ratings below 3 ÷ rated orders | Bad experiences | ↓ | 1.7% |

## How the team should use it

* **Weekly review:** WOU trend plus its drivers (WAU, conversion, retention). A WOU move without a driver move
  usually means seasonality (holidays) or a data problem.
* **Every experiment** names one primary metric from the tree and lists all four guardrails.
* **Alerts:** payment failure rate by platform × app version × payment method, and p90 wait by cafeteria and hour
  (see the [RCA](rca_order_drop.md) for why).
