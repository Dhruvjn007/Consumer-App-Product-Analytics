# Tableau Public build guide (Phase 9)

Step-by-step instructions to build the CafeHub dashboard in **Tableau Public** from the extracts in
[`data/tableau/`](../data/tableau/). Tableau Public cannot connect to a local PostgreSQL database, so every sheet
uses these pre-aggregated CSVs (regenerate them with `python -m src.export_tableau_extracts`).

**Rule for every rate:** always compute rates as `SUM(numerator) / SUM(denominator)` in a calculated field. Never
average a pre-computed rate column (for example `AVG([conversion])`), because that weights a quiet day the same as a
busy one.

---

## 0. Setup

1. Open Tableau Public → **Connect → Text file** → `daily_kpis.csv`.
2. Add the other four files as **separate data sources** (Data → New Data Source): `funnel_steps.csv`,
   `cohort_retention.csv`, `ab_test_daily.csv`, `orders_hourly.csv`. They are at different grains, so do not join them.
3. In each source check the types: `date` / `cohort_week` → Date; `cafeteria`, `hour`, `step_order`,
   `week_number`, `exp_week` → Number (whole), but drag `cafeteria` and `hour` to **Dimensions**;
   `is_lunch_rush` → Boolean.
4. Dashboard size: **Fixed, 1366 × 900** for every page.

### Colour and layout guide

| Role | Colour |
|---|---|
| Primary series / "good" baseline | Blue `#2a78d6` |
| Comparison series / "problem" highlight (rush, treatment, incident) | Orange `#eb6834` |
| Third category (e.g. web) | Aqua `#1baf7a` |
| Fourth category | Yellow `#eda100` |
| Context / everything else | Grey `#9a9893` |
| Sequential (heatmaps) | Blue ramp, light `#cde2fb` → dark `#0d366b` (Tableau: *Blue* sequential, or a custom palette with these two ends) |
| Background | `#fcfcfb`, text `#0b0b0b`, secondary text `#52514e` |

* Keep the same colour for the same thing on every page (android is always blue, iOS orange, web aqua; control blue, treatment orange).
* Layout: title + one-line takeaway at the top, filters in **one row** under the title, KPI tiles next, charts below.
* Font: Tableau Book; titles 16 pt bold, axis labels 9 pt grey. Remove the gridlines that you do not need and keep the rest light grey.
* Use direct labels only where they carry the story (the last point of a line, the bar you are highlighting).

---

## Page 1 · Executive KPIs (data source: `daily_kpis`)

### Calculated fields (copy-paste)

```
// Conversion (orders per session)
SUM([completed_orders]) / SUM([sessions])

// AOV
SUM([gmv_inr]) / SUM([completed_orders])

// Cancellation Rate
SUM([cancelled_orders]) / SUM([orders])

// Payment Failure Rate
SUM([payment_failed]) / SUM([payment_attempts])

// Avg Wait (min)
SUM([total_wait_min]) / SUM([completed_orders])

// Week
DATETRUNC('week', [date], 'monday')
```

> **WAU / weekly ordering users:** `daily_kpis` is pre-aggregated by day, so distinct users cannot be re-counted across
> days. Use `SUM([active_users])` as "user-days" for daily charts. For the weekly North Star tile, add
> `reports/key_numbers.json` values as a text box, or export a weekly extract (one line in
> `src/export_tableau_extracts.py`) if you want it interactive.

### Sheets

| Sheet | Build |
|---|---|
| KPI tile: Orders | Text mark, `SUM([completed_orders])`, format `#,##0` |
| KPI tile: GMV | Text, `SUM([gmv_inr])`, format `₹#,##0,,.0"M"` or lakh |
| KPI tile: AOV | Text, `[AOV]`, format `₹#,##0` |
| KPI tile: Conversion | Text, `[Conversion (orders per session)]`, format `0.0%` |
| KPI tile: Active user-days | Text, `SUM([active_users])` |
| Weekly orders trend | Columns: `[Week]` (exact date, continuous). Rows: `SUM([completed_orders])`. Line, blue. Add an annotation on the week of 18 May: "iOS 4.2.0 payment bug". |
| GMV and AOV | Two separate small sheets (never a dual axis): GMV bars by week, AOV line by week. |

### Filters (apply to all sheets using this data source)

`client`, `cafeteria`, `platform` (multi-select dropdowns) and `date` (range slider). Put them in one row under the title.

---

## Page 2 · Funnel (data source: `funnel_steps`)

### Parameter

* **Create Parameter** → name `Lunch window`, type String, list: `All`, `Rush (12:45-13:30)`, `Non-rush`. Show the parameter control.

### Calculated fields

```
// Rush Filter
CASE [Lunch window]
  WHEN 'All' THEN TRUE
  WHEN 'Rush (12:45-13:30)' THEN [is_lunch_rush]
  WHEN 'Non-rush' THEN NOT [is_lunch_rush] AND [meal_slot] = 'lunch'
END

// Sessions at first step (for % of top)
{ FIXED [platform], [meal_slot], [is_lunch_rush], [user_type], [date] :
  SUM(IF [step_order] = 1 THEN [sessions_reached] END) }

// % of App Opens  (use as a table calc instead if you prefer)
SUM([sessions_reached]) / WINDOW_MAX(SUM([sessions_reached]))

// Step Conversion (vs previous step)
SUM([sessions_reached]) / LOOKUP(SUM([sessions_reached]), -1)
```

Set both table calculations to **Compute using → step** (sorted by `step_order`).

### Sheets

| Sheet | Build |
|---|---|
| Funnel | Rows: `step` (sorted by `MIN(step_order)`). Columns: `% of App Opens`. Horizontal bars, blue. Label: `% of App Opens` and `Step Conversion`. Filter: `Rush Filter` = True. |
| Funnel by platform | Same as above, Colour: `platform` (android blue, ios orange, web aqua), side-by-side bars. Highlights web's lower checkout → order. |
| Rush vs non-rush | Columns: `step`; Rows: `Step Conversion`; Colour: `is_lunch_rush` (False blue, True orange); filter `meal_slot` = lunch. |

Filters: `platform`, `meal_slot`, `user_type`, `date`. Action: clicking a platform bar filters the funnel sheet.

---

## Page 3 · Retention (data source: `cohort_retention`)

### Calculated fields

```
// Retention Rate (weighted)
SUM([retained_users]) / SUM([cohort_size])

// Cohort Size (week 0 only, avoids double counting)
SUM(IF [week_number] = 0 THEN [cohort_size] END)
```

### Sheets

| Sheet | Build |
|---|---|
| Cohort heatmap | Rows: `cohort_week` (exact date, discrete). Columns: `week_number` (discrete, 0–16). Colour: `Retention Rate (weighted)` sequential blue, fixed range 0–80%. Mark: Square. Label: retention, `0%`. |
| Retention curves by channel | Columns: `week_number` (continuous, 0–12). Rows: `Retention Rate (weighted)`. Colour: `acquisition_channel` (referral blue, cafeteria_qr orange, organic aqua, hr_onboarding_email yellow). Label the line ends. |
| Week-4 retention by channel | Bars, filter `week_number` = 4, sorted descending. |

Filter: `acquisition_channel` (applies to both), `cohort_week` range.
Add a text box with the aha-moment finding from the README (first order within 3 days → 53% vs 31% week-4 retention).

---

## Page 4 · A/B test (data source: `ab_test_daily`)

### Calculated fields

```
// Conversion
SUM([lunch_orders]) / SUM([lunch_sessions])

// Conversion Control
SUM(IF [variant] = 'control' THEN [lunch_orders] END) / SUM(IF [variant] = 'control' THEN [lunch_sessions] END)

// Conversion Treatment
SUM(IF [variant] = 'treatment' THEN [lunch_orders] END) / SUM(IF [variant] = 'treatment' THEN [lunch_sessions] END)

// Lift (pp)
([Conversion Treatment] - [Conversion Control]) * 100

// SE of Difference
SQRT( [Conversion Control] * (1 - [Conversion Control]) / SUM(IF [variant] = 'control' THEN [lunch_sessions] END)
    + [Conversion Treatment] * (1 - [Conversion Treatment]) / SUM(IF [variant] = 'treatment' THEN [lunch_sessions] END) )

// CI Low (pp)
[Lift (pp)] - 1.96 * [SE of Difference] * 100

// CI High (pp)
[Lift (pp)] + 1.96 * [SE of Difference] * 100

// Cancellation Rate
SUM([cancellations]) / SUM([placed_orders])

// Avg Wait (min)
SUM([total_wait_min]) / SUM([completed_orders])
```

### Sheets

| Sheet | Build |
|---|---|
| Daily conversion by variant | Columns: `date` (exact, continuous); Rows: `Conversion`; Colour: `variant` (control blue, treatment orange). Filter weekdays only (`WEEKDAY([date])` not in 1, 7) since weekend lunch volume is tiny. |
| Lift by week with CI | Columns: `exp_week` (discrete). Rows: `Lift (pp)` as a circle, plus `CI Low (pp)` and `CI High (pp)` on a shared axis using **Measure Values** with a Gantt bar between them (or a reference band). Add a reference line at 0. |
| Guardrails table | Rows: `variant`; Measures: `Conversion`, `Avg Wait (min)`, `Cancellation Rate`. Text table. |
| Headline tile | Text: "+3.4 pp lunch conversion, −30% wait, +2.1 pp cancellations → SHIP" (from the readout). |

---

## Page 5 · Operations (data source: `orders_hourly`)

### Calculated fields

```
// Avg Wait (weighted)
SUM([total_wait_min]) / SUM([orders])

// Orders per Day
SUM([orders]) / COUNTD([date])
```

### Sheets

| Sheet | Build |
|---|---|
| Orders heatmap | Rows: `cafeteria` (discrete). Columns: `hour` (discrete, 8–21). Colour: `Orders per Day` sequential blue. Mark: Square. |
| Wait-time heatmap | Same layout, Colour: `Avg Wait (weighted)` sequential blue (or orange ramp to separate it from orders). The 13:00 column lights up = lunch rush. |
| Orders by hour and meal slot | Columns: `hour`; Rows: `SUM([orders])`; Colour: `meal_slot` (breakfast blue, lunch orange, snacks aqua, dinner yellow). Stacked bars. |

Filters: `client`, `cafeteria`, `meal_slot`, `date`. Action: selecting a cafeteria row in the orders heatmap filters the wait heatmap.

---

## Publish

1. **File → Save to Tableau Public** as "CafeHub Product Analytics".
2. On Tableau Public, set the workbook to show tabs as pages and add the description from the README pitch line.
3. Take a screenshot of each page and save them as `dashboard/page1_kpis.png` … `dashboard/page5_operations.png`.
4. In `README.md` replace the "Tableau dashboard coming soon" placeholder with the public link and the page-1 screenshot,
   then commit: `git add dashboard README.md && git commit -m "docs: add Tableau Public dashboard"`.
