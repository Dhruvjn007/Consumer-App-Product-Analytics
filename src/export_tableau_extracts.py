"""
Export flat, dashboard-ready CSVs for Tableau Public into data/tableau/.

Tableau Public cannot connect to a local PostgreSQL database, so the
dashboard is built on these extracts instead. Each extract is pre-aggregated
to the grain the dashboard needs, which keeps the files small.

Run:  python -m src.export_tableau_extracts
"""
from src import config
from src.db import run_sql

EXTRACTS = {

    # ---------------------------------------------------------------- KPIs
    "daily_kpis": """
        WITH s AS (
            SELECT s.session_date AS date, u.client_id, u.cafeteria_id, s.platform,
                   COUNT(DISTINCT s.user_id) AS active_users, COUNT(*) AS sessions
            FROM sessions s JOIN users u USING (user_id)
            GROUP BY 1, 2, 3, 4
        ), o AS (
            SELECT o.placed_ts::date AS date, u.client_id, o.cafeteria_id, u.platform,
                   COUNT(*) FILTER (WHERE o.status <> 'payment_failed')                AS orders,
                   COUNT(*) FILTER (WHERE o.status = 'completed')                      AS completed_orders,
                   COUNT(*) FILTER (WHERE o.status = 'cancelled')                      AS cancelled_orders,
                   COUNT(*) FILTER (WHERE o.status = 'payment_failed')                 AS payment_failed,
                   COUNT(*)                                                            AS payment_attempts,
                   COALESCE(SUM(o.net_amount) FILTER (WHERE o.status = 'completed'), 0) AS gmv_inr,
                   SUM(o.wait_time_min) FILTER (WHERE o.status = 'completed')           AS total_wait_min
            FROM orders o JOIN users u USING (user_id)
            GROUP BY 1, 2, 3, 4
        )
        SELECT s.date, c.client_name AS client, s.cafeteria_id AS cafeteria, s.platform,
               s.active_users, s.sessions,
               COALESCE(o.orders, 0) AS orders, COALESCE(o.completed_orders, 0) AS completed_orders,
               COALESCE(o.cancelled_orders, 0) AS cancelled_orders,
               COALESCE(o.payment_failed, 0) AS payment_failed, COALESCE(o.payment_attempts, 0) AS payment_attempts,
               COALESCE(o.gmv_inr, 0) AS gmv_inr,
               ROUND(o.gmv_inr / NULLIF(o.completed_orders, 0), 2)                         AS aov_inr,
               ROUND(o.cancelled_orders::numeric / NULLIF(o.orders, 0), 4)                 AS cancellation_rate,
               ROUND(o.payment_failed::numeric / NULLIF(o.payment_attempts, 0), 4)         AS payment_failure_rate,
               ROUND(o.total_wait_min / NULLIF(o.completed_orders, 0), 2)                  AS avg_wait_min,
               COALESCE(o.total_wait_min, 0)                                               AS total_wait_min
        FROM s
        LEFT JOIN o USING (date, client_id, cafeteria_id, platform)
        JOIN clients c ON c.client_id = s.client_id
        ORDER BY 1, 2, 3, 4""",

    # -------------------------------------------------------------- funnel
    "funnel_steps": """
        WITH fo AS (SELECT user_id, MIN(placed_ts) AS first_ts FROM orders WHERE status = 'completed' GROUP BY 1),
        s AS (
            SELECT s.*, CASE WHEN fo.first_ts IS NULL OR s.session_start <= fo.first_ts THEN 'new' ELSE 'returning' END AS user_type
            FROM sessions s LEFT JOIN fo USING (user_id)
        ), steps AS (
            SELECT session_date, platform, meal_slot, is_lunch_rush, user_type, 'app_open' AS step, 1 AS step_order FROM s WHERE reached_open
            UNION ALL SELECT session_date, platform, meal_slot, is_lunch_rush, user_type, 'menu_view', 2 FROM s WHERE reached_menu
            UNION ALL SELECT session_date, platform, meal_slot, is_lunch_rush, user_type, 'add_to_cart', 3 FROM s WHERE reached_cart
            UNION ALL SELECT session_date, platform, meal_slot, is_lunch_rush, user_type, 'checkout_start', 4 FROM s WHERE reached_checkout
            UNION ALL SELECT session_date, platform, meal_slot, is_lunch_rush, user_type, 'order_placed', 5 FROM s WHERE reached_order
        )
        SELECT session_date AS date, platform, meal_slot, is_lunch_rush, user_type, step, step_order,
               COUNT(*) AS sessions_reached
        FROM steps GROUP BY 1, 2, 3, 4, 5, 6, 7 ORDER BY 1, 2, 3, 4, 5, 7""",

    # ----------------------------------------------------------- retention
    "cohort_retention": """
        WITH wk AS (
            SELECT DISTINCT o.user_id,
                   FLOOR(EXTRACT(EPOCH FROM (o.placed_ts - u.signup_ts)) / (7 * 86400))::int AS week_number
            FROM orders o JOIN users u USING (user_id) WHERE o.status = 'completed'
        ), u AS (
            SELECT user_id, date_trunc('week', signup_ts)::date AS cohort_week, acquisition_channel, signup_ts FROM users
        ), sizes AS (
            SELECT cohort_week, acquisition_channel, COUNT(*) AS cohort_size FROM u GROUP BY 1, 2
        )
        SELECT u.cohort_week, u.acquisition_channel, n AS week_number, s.cohort_size,
               COUNT(wk.user_id) AS retained_users,
               ROUND(COUNT(wk.user_id)::numeric / s.cohort_size, 4) AS retention_rate
        FROM u
        JOIN sizes s USING (cohort_week, acquisition_channel)
        CROSS JOIN generate_series(0, 24) AS n
        LEFT JOIN wk ON wk.user_id = u.user_id AND wk.week_number = n
        WHERE u.cohort_week + (7 * (n + 1) + 7) <= DATE '2026-06-29'
        GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3""",

    # ------------------------------------------------------------ A/B test
    "ab_test_daily": """
        WITH s AS (
            SELECT s.session_date AS date, a.variant,
                   COUNT(DISTINCT s.user_id) AS users, COUNT(*) AS lunch_sessions,
                   COUNT(*) FILTER (WHERE s.reached_order) AS lunch_orders
            FROM sessions s JOIN experiment_assignments a USING (user_id)
            WHERE s.meal_slot = 'lunch' AND s.session_start >= a.assigned_ts
              AND s.session_date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
            GROUP BY 1, 2
        ), o AS (
            SELECT o.placed_ts::date AS date, a.variant,
                   COUNT(*) FILTER (WHERE o.status = 'completed') AS completed_orders,
                   SUM(o.wait_time_min) FILTER (WHERE o.status = 'completed') AS total_wait_min,
                   COUNT(*) FILTER (WHERE o.status <> 'payment_failed') AS placed_orders,
                   COUNT(*) FILTER (WHERE o.status = 'cancelled') AS cancellations
            FROM orders o JOIN experiment_assignments a USING (user_id)
            WHERE o.meal_slot = 'lunch' AND o.placed_ts >= a.assigned_ts
              AND o.placed_ts::date BETWEEN DATE '2026-04-06' AND DATE '2026-05-03'
            GROUP BY 1, 2
        )
        SELECT s.date, s.variant, ((s.date - DATE '2026-04-06') / 7 + 1) AS exp_week,
               s.users, s.lunch_sessions, s.lunch_orders,
               ROUND(s.lunch_orders::numeric / s.lunch_sessions, 4) AS conversion,
               ROUND(o.total_wait_min / NULLIF(o.completed_orders, 0), 2) AS avg_wait_min,
               o.total_wait_min, o.completed_orders, o.placed_orders, o.cancellations
        FROM s LEFT JOIN o USING (date, variant)
        ORDER BY 1, 2""",

    # ---------------------------------------------------------- operations
    "orders_hourly": """
        SELECT o.placed_ts::date AS date, EXTRACT(HOUR FROM o.placed_ts)::int AS hour, o.meal_slot,
               o.cafeteria_id AS cafeteria, c.client_name AS client,
               COUNT(*) AS orders,
               ROUND(AVG(o.wait_time_min), 2) AS avg_wait_min,
               SUM(o.wait_time_min) AS total_wait_min
        FROM orders o JOIN cafeterias cf USING (cafeteria_id) JOIN clients c ON c.client_id = cf.client_id
        WHERE o.status = 'completed'
        GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 4""",
}


def main():
    config.DATA_TABLEAU.mkdir(parents=True, exist_ok=True)
    for name, sql in EXTRACTS.items():
        df = run_sql(sql)
        path = config.DATA_TABLEAU / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"  {name:<20}{len(df):>10,} rows  ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
