-- =====================================================================
-- 02  Funnel analysis (session level)
-- app_open -> menu_view -> add_to_cart -> checkout_start -> order_placed
-- The `sessions` view (00b_indexes_views.sql) already enforces strict
-- ordering: a step only counts if it happened after the previous one,
-- using MIN(event_ts) FILTER (WHERE event_name = ...) per session.
--
-- The iOS payment incident weeks (18-31 May) are excluded from the
-- baseline funnel so they do not distort the "normal" picture; the
-- incident is analysed separately in 05_root_cause_analysis.sql.
-- =====================================================================

-- name: funnel_overall
WITH base AS (
    SELECT * FROM sessions
    WHERE session_date NOT BETWEEN DATE '2026-05-18' AND DATE '2026-05-31'
)
SELECT step, step_order, sessions_reached,
       ROUND(sessions_reached::numeric / FIRST_VALUE(sessions_reached) OVER (ORDER BY step_order), 4) AS overall_conversion,
       ROUND(sessions_reached::numeric / LAG(sessions_reached) OVER (ORDER BY step_order), 4)         AS step_conversion,
       ROUND(1 - sessions_reached::numeric / LAG(sessions_reached) OVER (ORDER BY step_order), 4)     AS step_drop_off
FROM (
    SELECT 'app_open' AS step, 1 AS step_order, COUNT(*) FILTER (WHERE reached_open) AS sessions_reached FROM base
    UNION ALL SELECT 'menu_view', 2, COUNT(*) FILTER (WHERE reached_menu) FROM base
    UNION ALL SELECT 'add_to_cart', 3, COUNT(*) FILTER (WHERE reached_cart) FROM base
    UNION ALL SELECT 'checkout_start', 4, COUNT(*) FILTER (WHERE reached_checkout) FROM base
    UNION ALL SELECT 'order_placed', 5, COUNT(*) FILTER (WHERE reached_order) FROM base
) f
ORDER BY step_order;

-- name: funnel_by_segment
-- Step-to-step conversion rates for any segment. One row per segment value.
-- segment_type: platform, meal_slot, rush (lunch only), user_type, client
WITH first_order AS (
    SELECT user_id, MIN(placed_ts) AS first_completed_ts
    FROM orders WHERE status = 'completed' GROUP BY 1
), base AS (
    SELECT s.*, c.client_name,
           CASE WHEN f.first_completed_ts IS NULL OR s.session_start <= f.first_completed_ts
                THEN 'new' ELSE 'returning' END AS user_type
    FROM sessions s
    JOIN users u USING (user_id)
    JOIN clients c ON c.client_id = u.client_id
    LEFT JOIN first_order f USING (user_id)
    WHERE s.session_date NOT BETWEEN DATE '2026-05-18' AND DATE '2026-05-31'
), seg AS (
    SELECT 'platform' AS segment_type, platform AS segment, * FROM base
    UNION ALL SELECT 'meal_slot', meal_slot, * FROM base
    UNION ALL SELECT 'lunch_rush', CASE WHEN is_lunch_rush THEN 'rush 12:45-13:30' ELSE 'non-rush lunch' END, *
              FROM base WHERE meal_slot = 'lunch'
    UNION ALL SELECT 'user_type', user_type, * FROM base
    UNION ALL SELECT 'client', client_name, * FROM base
)
SELECT segment_type, segment,
       COUNT(*)                                                                                 AS sessions,
       ROUND(AVG(reached_menu::int), 4)                                                         AS open_to_menu,
       ROUND(COUNT(*) FILTER (WHERE reached_cart)::numeric     / NULLIF(COUNT(*) FILTER (WHERE reached_menu), 0), 4)     AS menu_to_cart,
       ROUND(COUNT(*) FILTER (WHERE reached_checkout)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_cart), 0), 4)     AS cart_to_checkout,
       ROUND(COUNT(*) FILTER (WHERE reached_order)::numeric    / NULLIF(COUNT(*) FILTER (WHERE reached_checkout), 0), 4) AS checkout_to_order,
       ROUND(AVG(reached_order::int), 4)                                                        AS overall_conversion
FROM seg
GROUP BY segment_type, segment
ORDER BY segment_type, sessions DESC;

-- name: lunch_rush_wait
-- Wait time for completed order_now lunch orders inside vs outside the rush.
SELECT CASE WHEN placed_ts::time >= '12:45' AND placed_ts::time < '13:30' THEN 'rush 12:45-13:30'
            ELSE 'non-rush lunch' END AS window,
       COUNT(*) AS completed_orders,
       ROUND(AVG(wait_time_min), 1) AS avg_wait_min,
       ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY wait_time_min))::numeric, 1) AS median_wait_min,
       ROUND(AVG((wait_time_min > 20)::int), 4) AS share_over_20_min
FROM orders
WHERE status = 'completed' AND meal_slot = 'lunch' AND order_type = 'order_now'
GROUP BY 1 ORDER BY 1;

-- name: lunch_by_15min
-- Menu -> cart conversion and wait by 15-minute bucket across lunch.
WITH s AS (
    SELECT date_trunc('hour', session_start)
           + INTERVAL '15 min' * FLOOR(EXTRACT(MINUTE FROM session_start) / 15) AS bucket_ts, *
    FROM sessions
    WHERE meal_slot = 'lunch' AND session_date NOT BETWEEN DATE '2026-05-18' AND DATE '2026-05-31'
), w AS (
    SELECT to_char(date_trunc('hour', placed_ts) + INTERVAL '15 min' * FLOOR(EXTRACT(MINUTE FROM placed_ts) / 15), 'HH24:MI') AS bucket,
           AVG(wait_time_min) AS avg_wait_min
    FROM orders WHERE status = 'completed' AND meal_slot = 'lunch' AND order_type = 'order_now'
    GROUP BY 1
)
SELECT to_char(s.bucket_ts, 'HH24:MI') AS bucket,
       COUNT(*) AS sessions,
       ROUND(COUNT(*) FILTER (WHERE reached_cart)::numeric / NULLIF(COUNT(*) FILTER (WHERE reached_menu), 0), 4) AS menu_to_cart,
       ROUND(MAX(w.avg_wait_min), 1) AS avg_wait_min
FROM s LEFT JOIN w ON w.bucket = to_char(s.bucket_ts, 'HH24:MI')
GROUP BY 1 ORDER BY 1;

-- name: time_to_convert
-- Minutes from app_open to order_placed for converting sessions.
SELECT width_bucket(minutes_to_order, 0, 10, 20) AS bucket,
       MIN(minutes_to_order) AS bucket_min, MAX(minutes_to_order) AS bucket_max,
       COUNT(*) AS sessions
FROM sessions WHERE reached_order
GROUP BY 1 ORDER BY 1;

-- name: time_to_convert_summary
SELECT ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY minutes_to_order))::numeric, 2) AS median_min,
       ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY minutes_to_order))::numeric, 2) AS p90_min,
       ROUND(AVG(minutes_to_order)::numeric, 2) AS mean_min
FROM sessions WHERE reached_order;

-- name: rush_opportunity
-- Opportunity sizing: if rush-hour menu->cart conversion matched the
-- non-rush lunch rate, how many extra orders per (weekday-heavy) week?
-- extra orders = rush menu views x (non-rush rate - rush rate) x rush cart->order rate
WITH base AS (
    SELECT * FROM sessions
    WHERE meal_slot = 'lunch' AND session_date NOT BETWEEN DATE '2026-05-18' AND DATE '2026-05-31'
), r AS (
    SELECT is_lunch_rush,
           COUNT(*) FILTER (WHERE reached_menu) AS menu_views,
           COUNT(*) FILTER (WHERE reached_cart)::numeric / COUNT(*) FILTER (WHERE reached_menu) AS menu_to_cart,
           COUNT(*) FILTER (WHERE reached_order)::numeric / COUNT(*) FILTER (WHERE reached_cart) AS cart_to_order,
           COUNT(DISTINCT date_trunc('week', session_start)) AS weeks
    FROM base GROUP BY 1
)
SELECT ROUND(rush.menu_views::numeric / rush.weeks, 0)                         AS rush_menu_views_per_week,
       ROUND(rush.menu_to_cart, 4)                                             AS rush_menu_to_cart,
       ROUND(off.menu_to_cart, 4)                                              AS nonrush_menu_to_cart,
       ROUND(rush.cart_to_order, 4)                                            AS rush_cart_to_order,
       ROUND(rush.menu_views::numeric / rush.weeks
             * (off.menu_to_cart - rush.menu_to_cart) * rush.cart_to_order, 0) AS extra_orders_per_week,
       rush.weeks
FROM r rush, r off
WHERE rush.is_lunch_rush AND NOT off.is_lunch_rush;

-- name: recent_weekly_orders
-- Average weekly orders placed over the last 4 full weeks (for context).
SELECT ROUND(AVG(n), 0) AS avg_weekly_orders_placed
FROM (SELECT date_trunc('week', session_start), COUNT(*) FILTER (WHERE reached_order) AS n
      FROM sessions WHERE session_date BETWEEN DATE '2026-06-01' AND DATE '2026-06-28' GROUP BY 1) t;
