-- =====================================================================
-- 01  Metric framework: North Star, supporting and guardrail metrics
-- All queries read events_clean / sessions (deduplicated) and orders.
-- Weeks start on Monday (date_trunc('week')), local time Asia/Kolkata.
-- =====================================================================

-- name: weekly_north_star
-- North Star = Weekly Ordering Users (WOU): distinct users with >= 1
-- COMPLETED order in the week. Also: WAU, orders per active user, GMV, AOV.
WITH wau AS (
    SELECT date_trunc('week', session_start)::date AS week, COUNT(DISTINCT user_id) AS wau,
           COUNT(*) AS sessions
    FROM sessions GROUP BY 1
), ord AS (
    SELECT date_trunc('week', placed_ts)::date AS week,
           COUNT(DISTINCT user_id)              AS weekly_ordering_users,
           COUNT(*)                             AS completed_orders,
           SUM(net_amount)                      AS gmv_inr,
           AVG(net_amount)                      AS aov_inr
    FROM orders WHERE status = 'completed' GROUP BY 1
)
SELECT w.week, w.wau, w.sessions, o.weekly_ordering_users, o.completed_orders,
       ROUND(o.completed_orders::numeric / w.wau, 3)               AS orders_per_active_user,
       ROUND(o.weekly_ordering_users::numeric / w.wau, 3)          AS ordering_share_of_wau,
       ROUND(o.gmv_inr, 0)                                          AS gmv_inr,
       ROUND(o.aov_inr, 1)                                          AS aov_inr
FROM wau w JOIN ord o USING (week)
ORDER BY w.week;

-- name: daily_active_users
SELECT session_date AS day, COUNT(DISTINCT user_id) AS dau,
       EXTRACT(ISODOW FROM session_date) >= 6 AS is_weekend
FROM sessions GROUP BY 1 ORDER BY 1;

-- name: monthly_stickiness
-- Stickiness = average WEEKDAY DAU / MAU (cafeterias are mostly closed
-- at weekends, so weekend days would understate habit).
WITH dau AS (
    SELECT session_date AS day, COUNT(DISTINCT user_id) AS dau
    FROM sessions WHERE EXTRACT(ISODOW FROM session_date) < 6 GROUP BY 1
), mau AS (
    SELECT date_trunc('month', session_start)::date AS month, COUNT(DISTINCT user_id) AS mau
    FROM sessions GROUP BY 1
)
SELECT m.month, m.mau, ROUND(AVG(d.dau), 0) AS avg_weekday_dau,
       ROUND(AVG(d.dau) / m.mau, 3) AS stickiness_dau_mau
FROM mau m JOIN dau d ON date_trunc('month', d.day)::date = m.month
GROUP BY m.month, m.mau ORDER BY m.month;

-- name: kpi_summary
-- One row with every supporting and guardrail metric over the full period.
WITH s AS (
    SELECT COUNT(*) AS sessions, COUNT(*) FILTER (WHERE reached_order) AS sessions_with_order
    FROM sessions
), o AS (
    SELECT COUNT(*) FILTER (WHERE status = 'completed')                              AS completed_orders,
           COUNT(*) FILTER (WHERE status <> 'payment_failed')                        AS placed_orders,
           COUNT(*)                                                                  AS payment_attempts,
           COUNT(*) FILTER (WHERE status = 'cancelled')                              AS cancelled,
           COUNT(*) FILTER (WHERE status = 'payment_failed')                         AS payment_failed,
           SUM(net_amount) FILTER (WHERE status = 'completed')                       AS gmv,
           AVG(net_amount) FILTER (WHERE status = 'completed')                       AS aov,
           AVG(wait_time_min) FILTER (WHERE status = 'completed')                    AS avg_wait,
           PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY wait_time_min)
               FILTER (WHERE status = 'completed')                                   AS p90_wait,
           AVG(rating) FILTER (WHERE status = 'completed')                           AS avg_rating,
           AVG((rating < 3)::int) FILTER (WHERE rating IS NOT NULL)                  AS low_rating_rate,
           AVG((order_type = 'pre_order')::int) FILTER (WHERE status = 'completed')  AS preorder_share
    FROM orders
), rep AS (
    SELECT AVG((n >= 2)::int) AS repeat_order_rate
    FROM (SELECT user_id, COUNT(*) AS n FROM orders WHERE status = 'completed' GROUP BY 1) t
), wk AS (
    SELECT AVG(orders_per_user) AS orders_per_user_per_week
    FROM (SELECT date_trunc('week', placed_ts), COUNT(*)::numeric / COUNT(DISTINCT user_id) AS orders_per_user
          FROM orders WHERE status = 'completed' GROUP BY 1) t
)
SELECT s.sessions, o.completed_orders,
       ROUND(s.sessions_with_order::numeric / s.sessions, 4)         AS session_conversion_rate,
       ROUND(wk.orders_per_user_per_week, 3)                         AS orders_per_ordering_user_per_week,
       ROUND(o.aov, 1)                                                AS aov_inr,
       ROUND(o.gmv, 0)                                                AS gmv_inr,
       ROUND(rep.repeat_order_rate, 4)                                AS repeat_order_rate,
       ROUND(o.preorder_share, 4)                                     AS preorder_share,
       ROUND(o.avg_wait::numeric, 2)                                  AS avg_wait_min,
       ROUND(o.avg_rating::numeric, 2)                                AS avg_rating,
       ROUND(o.cancelled::numeric / o.placed_orders, 4)               AS cancellation_rate,
       ROUND(o.payment_failed::numeric / o.payment_attempts, 4)       AS payment_failure_rate,
       ROUND(o.p90_wait::numeric, 1)                                  AS p90_wait_min,
       ROUND(o.low_rating_rate::numeric, 4)                           AS rating_under_3_rate
FROM s, o, rep, wk;

-- name: weekly_guardrails
SELECT date_trunc('week', placed_ts)::date AS week,
       ROUND(AVG((status = 'cancelled')::int) FILTER (WHERE status <> 'payment_failed'), 4) AS cancellation_rate,
       ROUND(AVG((status = 'payment_failed')::int), 4)                                      AS payment_failure_rate,
       ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY wait_time_min)
              FILTER (WHERE status = 'completed'))::numeric, 1)                             AS p90_wait_min,
       ROUND(AVG((rating < 3)::int) FILTER (WHERE rating IS NOT NULL), 4)                   AS rating_under_3_rate
FROM orders GROUP BY 1 ORDER BY 1;

-- name: orders_by_slot_hour
SELECT meal_slot, EXTRACT(HOUR FROM placed_ts)::int AS hour, COUNT(*) AS completed_orders
FROM orders WHERE status = 'completed'
GROUP BY 1, 2 ORDER BY 2, 1;

-- name: orders_by_slot
SELECT meal_slot, COUNT(*) AS completed_orders,
       ROUND(COUNT(*)::numeric / SUM(COUNT(*)) OVER (), 4) AS share,
       ROUND(AVG(net_amount), 1) AS aov_inr,
       ROUND(AVG(wait_time_min), 1) AS avg_wait_min
FROM orders WHERE status = 'completed'
GROUP BY 1 ORDER BY completed_orders DESC;

-- name: aov_by_cuisine
SELECT v.cuisine, COUNT(*) AS completed_orders, ROUND(AVG(o.net_amount), 1) AS aov_inr
FROM orders o JOIN vendors v USING (vendor_id)
WHERE o.status = 'completed'
GROUP BY 1 ORDER BY aov_inr DESC;
