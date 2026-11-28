-- =====================================================================
-- 03  Cohort retention and activation
-- Retention definition: a user is "retained in week N" if they placed a
-- COMPLETED order in week N after signup, where week N covers days
-- [7N, 7N+7) since signup_ts. Week 0 = the first 7 days.
-- Only weeks that are fully observed (signup + 7(N+1) days <= 28 Jun 2026)
-- are counted, so young cohorts never look artificially bad.
-- =====================================================================

-- name: user_retention_base
-- One row per user with every attribute used in the retention analyses.
WITH first_order AS (
    SELECT DISTINCT ON (user_id) user_id, placed_ts AS first_order_ts, wait_time_min AS first_order_wait
    FROM orders WHERE status = 'completed'
    ORDER BY user_id, placed_ts
), wk AS (
    SELECT o.user_id, FLOOR(EXTRACT(EPOCH FROM (o.placed_ts - u.signup_ts)) / (7 * 86400))::int AS week_number
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
    GROUP BY 1, 2
)
SELECT u.user_id, u.platform, u.acquisition_channel, c.client_name,
       date_trunc('week', u.signup_ts)::date                                   AS cohort_week,
       u.signup_ts,
       f.first_order_ts,
       f.first_order_wait,
       FLOOR(EXTRACT(EPOCH FROM (f.first_order_ts - u.signup_ts)) / 86400)::int AS days_to_first_order,
       -- observation window long enough to measure week-4 retention?
       (u.signup_ts + INTERVAL '35 days' <= TIMESTAMPTZ '2026-06-29 00:00') AS week4_observable,
       EXISTS (SELECT 1 FROM wk WHERE wk.user_id = u.user_id AND wk.week_number = 4) AS retained_w4
FROM users u
JOIN clients c USING (client_id)
LEFT JOIN first_order f USING (user_id);

-- name: cohort_matrix
WITH wk AS (
    SELECT DISTINCT o.user_id,
           FLOOR(EXTRACT(EPOCH FROM (o.placed_ts - u.signup_ts)) / (7 * 86400))::int AS week_number
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
), cohorts AS (
    SELECT user_id, date_trunc('week', signup_ts)::date AS cohort_week, signup_ts FROM users
), sizes AS (
    SELECT cohort_week, COUNT(*) AS cohort_size, MAX(signup_ts) AS last_signup FROM cohorts GROUP BY 1
), grid AS (
    -- every (cohort, week_number) pair that is fully observed for the whole cohort
    SELECT s.cohort_week, s.cohort_size, n AS week_number
    FROM sizes s, generate_series(0, 24) AS n
    WHERE s.cohort_week + (7 * (n + 1) + 7) <= DATE '2026-06-29'
)
SELECT g.cohort_week, g.week_number, g.cohort_size,
       COUNT(DISTINCT wk.user_id) AS retained_users,
       ROUND(COUNT(DISTINCT wk.user_id)::numeric / g.cohort_size, 4) AS retention_rate
FROM grid g
LEFT JOIN cohorts c ON c.cohort_week = g.cohort_week
LEFT JOIN wk ON wk.user_id = c.user_id AND wk.week_number = g.week_number
GROUP BY 1, 2, 3
ORDER BY 1, 2;

-- name: retention_by_segment
-- Week-N retention curve (weeks 0-12) for any segment, user-weighted.
-- Each user only counts for weeks that are fully observed for them.
WITH wk AS (
    SELECT DISTINCT o.user_id,
           FLOOR(EXTRACT(EPOCH FROM (o.placed_ts - u.signup_ts)) / (7 * 86400))::int AS week_number
    FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
), fo AS (
    SELECT DISTINCT ON (user_id) user_id, wait_time_min AS first_wait
    FROM orders WHERE status = 'completed' ORDER BY user_id, placed_ts
), u AS (
    SELECT u.user_id, u.signup_ts, u.acquisition_channel, u.platform,
           CASE WHEN fo.first_wait IS NULL THEN 'no order'
                WHEN fo.first_wait <= 10 THEN '<=10 min'
                WHEN fo.first_wait <= 20 THEN '10-20 min'
                ELSE '>20 min' END AS first_wait_bucket
    FROM users u LEFT JOIN fo USING (user_id)
), seg AS (
    SELECT 'all' AS segment_type, 'all users' AS segment, * FROM u
    UNION ALL SELECT 'acquisition_channel', acquisition_channel, * FROM u
    UNION ALL SELECT 'platform', platform, * FROM u
    UNION ALL SELECT 'first_wait_bucket', first_wait_bucket, * FROM u
)
SELECT s.segment_type, s.segment, n AS week_number,
       COUNT(*)                                        AS eligible_users,
       COUNT(wk.user_id)                               AS retained_users,
       ROUND(COUNT(wk.user_id)::numeric / COUNT(*), 4) AS retention_rate
FROM seg s
CROSS JOIN generate_series(0, 12) AS n
LEFT JOIN wk ON wk.user_id = s.user_id AND wk.week_number = n
WHERE s.signup_ts + INTERVAL '7 days' * (n + 1) <= TIMESTAMPTZ '2026-06-29 00:00'
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

-- name: activation_days_to_first_order
-- The "aha moment": week-4 retention by how fast the first order happened.
WITH base AS (
    SELECT u.user_id, u.signup_ts,
           FLOOR(EXTRACT(EPOCH FROM (f.first_ts - u.signup_ts)) / 86400)::int AS days_to_first
    FROM users u
    LEFT JOIN (SELECT user_id, MIN(placed_ts) AS first_ts FROM orders
               WHERE status = 'completed' GROUP BY 1) f USING (user_id)
    WHERE u.signup_ts + INTERVAL '35 days' <= TIMESTAMPTZ '2026-06-29 00:00'
), w4 AS (
    SELECT DISTINCT o.user_id FROM orders o JOIN users u USING (user_id)
    WHERE o.status = 'completed'
      AND o.placed_ts >= u.signup_ts + INTERVAL '28 days'
      AND o.placed_ts <  u.signup_ts + INTERVAL '35 days'
)
SELECT CASE WHEN days_to_first IS NULL THEN '5: never ordered'
            WHEN days_to_first <= 1 THEN '1: 0-1 days'
            WHEN days_to_first <= 3 THEN '2: 2-3 days'
            WHEN days_to_first <= 7 THEN '3: 4-7 days'
            ELSE '4: over 7 days' END AS days_to_first_order,
       COUNT(*) AS users,
       COUNT(w4.user_id) AS retained_w4,
       ROUND(COUNT(w4.user_id)::numeric / COUNT(*), 4) AS week4_retention
FROM base LEFT JOIN w4 USING (user_id)
GROUP BY 1 ORDER BY 1;

-- name: churn_trend
-- 21-day churn: among users with a completed order in week W, the share
-- with NO completed order in the 21 days after their last order of that week.
WITH wk_last AS (
    SELECT user_id, date_trunc('week', placed_ts)::date AS week, MAX(placed_ts) AS last_ts
    FROM orders WHERE status = 'completed' GROUP BY 1, 2
)
SELECT w.week,
       COUNT(*) AS ordering_users,
       COUNT(*) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM orders o
           WHERE o.user_id = w.user_id AND o.status = 'completed'
             AND o.placed_ts > w.last_ts AND o.placed_ts <= w.last_ts + INTERVAL '21 days')) AS churned_users,
       ROUND(COUNT(*) FILTER (WHERE NOT EXISTS (
           SELECT 1 FROM orders o
           WHERE o.user_id = w.user_id AND o.status = 'completed'
             AND o.placed_ts > w.last_ts AND o.placed_ts <= w.last_ts + INTERVAL '21 days'))::numeric
             / COUNT(*), 4) AS churn_rate_21d
FROM wk_last w
WHERE w.week + 7 + 21 <= DATE '2026-06-29'
GROUP BY 1 ORDER BY 1;
