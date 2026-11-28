-- =====================================================================
-- 04  A/B test: exp_preorder_lunch  (6 Apr - 3 May 2026, 50/50 users)
-- Unit of randomisation: user. Assignment happens at the user's first
-- session in the window (assigned_ts). Only sessions/orders at or after
-- assigned_ts and inside the window count.
-- Primary metric: lunch session conversion = lunch sessions with an
-- order_placed / all lunch sessions.
-- =====================================================================

-- name: assignment_counts
SELECT variant, COUNT(*) AS users, MIN(assigned_ts) AS first_assigned, MAX(assigned_ts) AS last_assigned
FROM experiment_assignments
WHERE experiment_id = 'exp_preorder_lunch'
GROUP BY 1 ORDER BY 1;

-- name: pre_period_baseline
-- Baseline for the power calculation: 4 weeks BEFORE the test
-- (9 Mar - 5 Apr) for users who were later assigned.
SELECT COUNT(*)                                       AS lunch_sessions,
       COUNT(*) FILTER (WHERE s.reached_order)        AS lunch_orders,
       ROUND(AVG(s.reached_order::int), 4)            AS lunch_conversion,
       COUNT(DISTINCT s.user_id)                      AS users,
       ROUND(COUNT(*)::numeric / COUNT(DISTINCT s.user_id), 2) AS lunch_sessions_per_user_4wk
FROM sessions s
JOIN experiment_assignments a USING (user_id)
WHERE s.meal_slot = 'lunch'
  AND s.session_date BETWEEN DATE '2026-03-09' AND DATE '2026-04-05';

-- name: exp_lunch_sessions
-- One row per lunch session in the experiment (session-level data).
SELECT s.session_id, s.user_id, a.variant, s.platform, c.client_name, s.session_date,
       ((s.session_date - DATE '2026-04-06') / 7 + 1) AS exp_week,
       s.is_lunch_rush, s.reached_order::int AS converted, s.used_preorder
FROM sessions s
JOIN experiment_assignments a USING (user_id)
JOIN users u USING (user_id)
JOIN clients c ON c.client_id = u.client_id
WHERE a.experiment_id = 'exp_preorder_lunch'
  AND s.meal_slot = 'lunch'
  AND s.session_start >= a.assigned_ts
  AND s.session_date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03';

-- name: primary_metric
SELECT a.variant,
       COUNT(*)                                AS lunch_sessions,
       COUNT(*) FILTER (WHERE s.reached_order) AS lunch_orders,
       ROUND(AVG(s.reached_order::int), 4)     AS lunch_conversion
FROM sessions s
JOIN experiment_assignments a USING (user_id)
WHERE s.meal_slot = 'lunch' AND s.session_start >= a.assigned_ts
  AND s.session_date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1 ORDER BY 1;

-- name: user_level
-- Per-user lunch sessions and orders (robustness check at the unit of
-- randomisation, and "lunch orders per user" secondary metric).
SELECT a.user_id, a.variant,
       COUNT(s.session_id)                        AS lunch_sessions,
       COUNT(s.session_id) FILTER (WHERE s.reached_order) AS lunch_orders
FROM experiment_assignments a
LEFT JOIN sessions s
       ON s.user_id = a.user_id AND s.meal_slot = 'lunch'
      AND s.session_start >= a.assigned_ts
      AND s.session_date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1, 2;

-- name: exp_lunch_orders
-- Order-level data for AOV, wait time, cancellation, payment failure, rating.
SELECT o.order_id, o.user_id, a.variant, o.order_type, o.status, o.net_amount,
       o.wait_time_min, o.rating, o.payment_method
FROM orders o
JOIN experiment_assignments a USING (user_id)
WHERE o.meal_slot = 'lunch' AND o.placed_ts >= a.assigned_ts
  AND o.placed_ts::date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03';

-- name: guardrails
SELECT a.variant,
       COUNT(*) FILTER (WHERE o.status <> 'payment_failed')                       AS placed_orders,
       COUNT(*) FILTER (WHERE o.status = 'cancelled')                             AS cancelled,
       ROUND(AVG((o.status = 'cancelled')::int) FILTER (WHERE o.status <> 'payment_failed'), 4) AS cancellation_rate,
       COUNT(*)                                                                    AS payment_attempts,
       COUNT(*) FILTER (WHERE o.status = 'payment_failed')                        AS payment_failed,
       ROUND(AVG((o.status = 'payment_failed')::int), 4)                          AS payment_failure_rate,
       ROUND(AVG(o.rating), 3)                                                    AS avg_rating
FROM orders o
JOIN experiment_assignments a USING (user_id)
WHERE o.meal_slot = 'lunch' AND o.placed_ts >= a.assigned_ts
  AND o.placed_ts::date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1 ORDER BY 1;

-- name: cancellation_by_order_type
SELECT a.variant, o.order_type,
       COUNT(*) AS placed_orders,
       ROUND(AVG((o.status = 'cancelled')::int), 4) AS cancellation_rate
FROM orders o
JOIN experiment_assignments a USING (user_id)
WHERE o.meal_slot = 'lunch' AND o.status <> 'payment_failed' AND o.placed_ts >= a.assigned_ts
  AND o.placed_ts::date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: daily_by_variant
SELECT s.session_date AS day, a.variant,
       COUNT(DISTINCT s.user_id)               AS users,
       COUNT(*)                                AS lunch_sessions,
       COUNT(*) FILTER (WHERE s.reached_order) AS lunch_orders,
       ROUND(AVG(s.reached_order::int), 4)     AS conversion
FROM sessions s
JOIN experiment_assignments a USING (user_id)
WHERE s.meal_slot = 'lunch' AND s.session_start >= a.assigned_ts
  AND s.session_date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: daily_orders_by_variant
SELECT o.placed_ts::date AS day, a.variant,
       ROUND(AVG(o.wait_time_min) FILTER (WHERE o.status = 'completed'), 2) AS avg_wait_min,
       COUNT(*) FILTER (WHERE o.status = 'cancelled') AS cancellations
FROM orders o
JOIN experiment_assignments a USING (user_id)
WHERE o.meal_slot = 'lunch' AND o.placed_ts >= a.assigned_ts
  AND o.placed_ts::date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
GROUP BY 1, 2 ORDER BY 1, 2;
