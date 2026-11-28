-- =====================================================================
-- 05  Root cause analysis: "Completed orders fell ~15% week over week in
--     the week of 18 May 2026. Why?"
-- Incident week = 18-24 May. Baseline week = 11-17 May.
-- =====================================================================

-- name: weekly_completed_orders
WITH w AS (
    SELECT date_trunc('week', placed_ts)::date AS week, COUNT(*) AS completed_orders
    FROM orders WHERE status = 'completed' GROUP BY 1
)
SELECT week, completed_orders,
       ROUND(completed_orders::numeric / LAG(completed_orders) OVER (ORDER BY week) - 1, 4) AS wow_change
FROM w ORDER BY week;

-- name: daily_orders_context
-- Step 1: is it real? Daily completed orders, sessions and events around
-- the incident, so a logging gap (events vanish) is easy to spot.
WITH o AS (
    SELECT placed_ts::date AS day, COUNT(*) FILTER (WHERE status = 'completed') AS completed_orders
    FROM orders GROUP BY 1
), s AS (
    SELECT session_date AS day, COUNT(*) AS sessions FROM sessions GROUP BY 1
), e AS (
    SELECT event_ts::date AS day, COUNT(*) AS events,
           COUNT(*) FILTER (WHERE app_version IS NULL OR platform IS NULL) AS events_missing_fields
    FROM events_clean GROUP BY 1
)
SELECT day, to_char(day, 'Dy') AS weekday, completed_orders, sessions, events, events_missing_fields
FROM o JOIN s USING (day) JOIN e USING (day)
WHERE day BETWEEN DATE '2026-04-27' AND DATE '2026-06-07'
ORDER BY day;

-- name: same_weekday_comparison
-- Incident week vs the average of the 4 previous weeks, by weekday.
WITH d AS (
    SELECT placed_ts::date AS day, COUNT(*) FILTER (WHERE status = 'completed') AS n
    FROM orders GROUP BY 1
)
SELECT EXTRACT(ISODOW FROM day)::int AS iso_dow, to_char(MIN(day), 'Dy') AS weekday,
       MAX(n) FILTER (WHERE day BETWEEN DATE '2026-05-18' AND DATE '2026-05-24') AS incident_week,
       ROUND(AVG(n) FILTER (WHERE day BETWEEN DATE '2026-04-20' AND DATE '2026-05-17'), 0) AS prior_4wk_avg
FROM d
WHERE day BETWEEN DATE '2026-04-20' AND DATE '2026-05-24'
GROUP BY 1 ORDER BY 1;

-- name: client_wow
-- Step 2: external factors (a client on WFH, a holiday in one city) would
-- show up as ONE client falling. A product bug hits all clients.
SELECT c.client_name, c.city,
       COUNT(*) FILTER (WHERE o.status = 'completed' AND o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17') AS week_0511,
       COUNT(*) FILTER (WHERE o.status = 'completed' AND o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24') AS week_0518,
       ROUND(COUNT(*) FILTER (WHERE o.status = 'completed' AND o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24')::numeric
             / NULLIF(COUNT(*) FILTER (WHERE o.status = 'completed' AND o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17'), 0) - 1, 4) AS wow_change
FROM orders o JOIN cafeterias cf USING (cafeteria_id) JOIN clients c ON c.client_id = cf.client_id
GROUP BY 1, 2 ORDER BY wow_change;

-- name: weekly_decomposition
-- Step 3: orders = active users x sessions per user x conversion,
-- where conversion = completed orders / sessions.
WITH s AS (
    SELECT date_trunc('week', session_start)::date AS week,
           COUNT(DISTINCT user_id) AS active_users, COUNT(*) AS sessions
    FROM sessions GROUP BY 1
), o AS (
    SELECT date_trunc('week', placed_ts)::date AS week, COUNT(*) AS completed_orders
    FROM orders WHERE status = 'completed' GROUP BY 1
)
SELECT week, active_users, sessions, completed_orders,
       ROUND(sessions::numeric / active_users, 3)      AS sessions_per_user,
       ROUND(completed_orders::numeric / sessions, 4)  AS conversion
FROM s JOIN o USING (week)
WHERE week BETWEEN DATE '2026-04-27' AND DATE '2026-06-08'
ORDER BY week;

-- name: platform_wow
-- Step 4a: segment by platform.
SELECT platform,
       COUNT(*) FILTER (WHERE period = 'base')     AS week_0511,
       COUNT(*) FILTER (WHERE period = 'incident') AS week_0518,
       ROUND(COUNT(*) FILTER (WHERE period = 'incident')::numeric / COUNT(*) FILTER (WHERE period = 'base') - 1, 4) AS wow_change,
       COUNT(*) FILTER (WHERE period = 'incident') - COUNT(*) FILTER (WHERE period = 'base') AS abs_change
FROM (
    SELECT u.platform,
           CASE WHEN o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17' THEN 'base'
                WHEN o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24' THEN 'incident' END AS period
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
) t
WHERE period IS NOT NULL
GROUP BY 1 ORDER BY wow_change;

-- name: ios_daily_by_version
-- Step 4b: iOS sessions and conversion by app_version per day.
SELECT session_date AS day, app_version,
       COUNT(*) AS sessions,
       ROUND(COUNT(*) FILTER (WHERE reached_order)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_checkout), 0), 4) AS checkout_to_order
FROM sessions
WHERE platform = 'ios' AND session_date BETWEEN DATE '2026-05-11' AND DATE '2026-06-07'
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: payment_failure_by_segment
-- Step 4c/5: payment failure rate by platform x app_version x payment
-- method, baseline week vs incident week.
SELECT e.platform, e.app_version, o.payment_method,
       CASE WHEN o.placed_ts::date <= DATE '2026-05-17' THEN 'week_0511' ELSE 'week_0518' END AS week,
       COUNT(*) AS payment_attempts,
       COUNT(*) FILTER (WHERE o.status = 'payment_failed') AS payment_failed,
       ROUND(AVG((o.status = 'payment_failed')::int), 4) AS payment_failure_rate
FROM orders o
JOIN LATERAL (
    -- the session's platform/version = the event that created the order
    SELECT platform, app_version FROM events_clean ev
    WHERE ev.user_id = o.user_id AND ev.event_ts = o.placed_ts
      AND ev.event_name IN ('order_placed', 'payment_failed')
    LIMIT 1
) e ON TRUE
WHERE o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-24'
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4;

-- name: funnel_by_platform_week
-- Step 5: where in the funnel? Step conversion by platform, both weeks.
SELECT platform,
       CASE WHEN session_date <= DATE '2026-05-17' THEN 'week_0511' ELSE 'week_0518' END AS week,
       COUNT(*) AS sessions,
       ROUND(AVG(reached_menu::int), 4) AS open_to_menu,
       ROUND(COUNT(*) FILTER (WHERE reached_cart)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_menu), 0), 4) AS menu_to_cart,
       ROUND(COUNT(*) FILTER (WHERE reached_checkout)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_cart), 0), 4) AS cart_to_checkout,
       ROUND(COUNT(*) FILTER (WHERE reached_order)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_checkout), 0), 4) AS checkout_to_order,
       ROUND(AVG(had_payment_failure::int), 4) AS sessions_with_payment_failure
FROM sessions
WHERE session_date BETWEEN DATE '2026-05-11' AND DATE '2026-05-24'
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: daily_payment_failed_events
SELECT event_ts::date AS day,
       COUNT(*) FILTER (WHERE platform = 'ios')      AS ios,
       COUNT(*) FILTER (WHERE platform = 'android')  AS android,
       COUNT(*) FILTER (WHERE platform = 'web')      AS web
FROM events_clean
WHERE event_name = 'payment_failed' AND event_ts::date BETWEEN DATE '2026-04-27' AND DATE '2026-06-14'
GROUP BY 1 ORDER BY 1;

-- name: vendor_offboarding
-- Step 6: red herring. Orders at the offboarded vendor and its cafeteria.
WITH v AS (SELECT vendor_id, cafeteria_id, vendor_name, cuisine, offboarded_date
           FROM vendors WHERE offboarded_date IS NOT NULL)
SELECT v.vendor_name, v.cuisine, v.cafeteria_id, v.offboarded_date,
       COUNT(*) FILTER (WHERE o.vendor_id = v.vendor_id AND o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17') AS vendor_orders_week_0511,
       COUNT(*) FILTER (WHERE o.vendor_id = v.vendor_id AND o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24') AS vendor_orders_week_0518,
       COUNT(*) FILTER (WHERE o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17') AS cafeteria_orders_week_0511,
       COUNT(*) FILTER (WHERE o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24') AS cafeteria_orders_week_0518
FROM v JOIN orders o ON o.cafeteria_id = v.cafeteria_id AND o.status = 'completed'
GROUP BY 1, 2, 3, 4;

-- name: segment_contribution
-- How much of the total drop does each segment explain?
WITH t AS (
    SELECT CASE WHEN u.platform = 'ios' AND o.payment_method = 'upi' THEN 'iOS + UPI'
                WHEN u.platform = 'ios' THEN 'iOS, other payment'
                ELSE initcap(u.platform) END AS segment,
           COUNT(*) FILTER (WHERE o.placed_ts::date BETWEEN DATE '2026-05-11' AND DATE '2026-05-17') AS week_0511,
           COUNT(*) FILTER (WHERE o.placed_ts::date BETWEEN DATE '2026-05-18' AND DATE '2026-05-24') AS week_0518
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
    GROUP BY 1
)
SELECT segment, week_0511, week_0518, week_0518 - week_0511 AS abs_change,
       ROUND(week_0518::numeric / week_0511 - 1, 4) AS wow_change,
       ROUND((week_0518 - week_0511)::numeric / SUM(week_0518 - week_0511) OVER (), 4) AS share_of_total_drop
FROM t ORDER BY abs_change;

-- name: impact_ios_upi
-- Step 7: impact and recovery. Weekly completed iOS + UPI orders vs the
-- pre-incident baseline (average of 4 weeks, 20 Apr - 17 May).
WITH w AS (
    SELECT date_trunc('week', o.placed_ts)::date AS week,
           COUNT(*) AS ios_upi_completed,
           SUM(o.net_amount) AS ios_upi_gmv
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed' AND u.platform = 'ios' AND o.payment_method = 'upi'
    GROUP BY 1
), b AS (
    SELECT AVG(ios_upi_completed) AS base_orders, SUM(ios_upi_gmv) / SUM(ios_upi_completed) AS base_aov
    FROM w WHERE week BETWEEN DATE '2026-04-20' AND DATE '2026-05-11'
)
SELECT w.week, w.ios_upi_completed, ROUND(b.base_orders, 0) AS baseline,
       ROUND(w.ios_upi_completed - b.base_orders, 0) AS gap_orders,
       ROUND((w.ios_upi_completed - b.base_orders) * b.base_aov, 0) AS gap_gmv_inr
FROM w, b
WHERE w.week BETWEEN DATE '2026-04-20' AND DATE '2026-06-22'
ORDER BY w.week;

-- name: ios_version_adoption
-- Share of iOS sessions on each version per day (rollout and fix adoption).
SELECT session_date AS day,
       ROUND(AVG((app_version = '4.1.0')::int), 3) AS v4_1_0,
       ROUND(AVG((app_version = '4.2.0')::int), 3) AS v4_2_0,
       ROUND(AVG((app_version = '4.2.1')::int), 3) AS v4_2_1
FROM sessions
WHERE platform = 'ios' AND session_date BETWEEN DATE '2026-05-14' AND DATE '2026-06-03'
GROUP BY 1 ORDER BY 1;
