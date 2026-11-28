-- =====================================================================
-- Indexes and helper views. Run AFTER the bulk load (faster loading).
-- =====================================================================
SET search_path TO cafehub;

CREATE INDEX idx_events_user_ts   ON events (user_id, event_ts);
CREATE INDEX idx_events_name      ON events (event_name);
CREATE INDEX idx_events_session   ON events (session_id);
CREATE INDEX idx_orders_user_ts   ON orders (user_id, placed_ts);
CREATE INDEX idx_orders_placed    ON orders (placed_ts);
CREATE INDEX idx_order_items_ord  ON order_items (order_id);

-- ---------------------------------------------------------------------
-- events_clean: the client SDK sometimes sends the same event twice
-- (same session, same name, same timestamp, different event_id).
-- Keep the first copy only. Every analysis reads from this view.
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW events_clean AS
SELECT event_id, user_id, session_id, event_ts, event_name, platform, app_version, meal_slot
FROM (
    SELECT e.*,
           ROW_NUMBER() OVER (PARTITION BY session_id, event_name, event_ts, user_id
                              ORDER BY event_id) AS rn
    FROM events e
) t
WHERE rn = 1;

CREATE INDEX idx_ec_session ON events_clean (session_id);
CREATE INDEX idx_ec_user_ts ON events_clean (user_id, event_ts);
CREATE INDEX idx_ec_name    ON events_clean (event_name);

-- ---------------------------------------------------------------------
-- sessions: one row per session with funnel flags (strict ordering:
-- a step only counts if it happened after the previous step).
-- Used by the funnel, A/B test and RCA analyses.
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW sessions AS
WITH step_times AS (
    SELECT session_id,
           MIN(user_id)                                                    AS user_id,
           MIN(platform)                                                   AS platform,
           MIN(app_version)                                                AS app_version,
           MIN(meal_slot)                                                  AS meal_slot,
           MIN(event_ts) FILTER (WHERE event_name = 'app_open')            AS t_open,
           MIN(event_ts) FILTER (WHERE event_name = 'menu_view')           AS t_menu,
           MIN(event_ts) FILTER (WHERE event_name = 'add_to_cart')         AS t_cart,
           MIN(event_ts) FILTER (WHERE event_name = 'checkout_start')      AS t_checkout,
           MIN(event_ts) FILTER (WHERE event_name = 'order_placed')        AS t_placed,
           BOOL_OR(event_name = 'payment_failed')                          AS had_payment_failure,
           BOOL_OR(event_name = 'preorder_slot_selected')                  AS used_preorder
    FROM events_clean
    GROUP BY session_id
)
SELECT s.session_id,
       s.user_id,
       s.platform,
       s.app_version,
       s.meal_slot,
       s.t_open                                       AS session_start,
       (s.t_open AT TIME ZONE 'Asia/Kolkata')::date   AS session_date,
       -- lunch rush = 12:45 to 13:30 local time
       (s.meal_slot = 'lunch'
        AND (s.t_open AT TIME ZONE 'Asia/Kolkata')::time >= '12:45'
        AND (s.t_open AT TIME ZONE 'Asia/Kolkata')::time <  '13:30') AS is_lunch_rush,
       TRUE                                                         AS reached_open,
       (s.t_menu     >= s.t_open)                                   IS TRUE AS reached_menu,
       (s.t_cart     >= s.t_menu)                                   IS TRUE AS reached_cart,
       (s.t_checkout >= s.t_cart AND s.t_cart >= s.t_menu)          IS TRUE AS reached_checkout,
       (s.t_placed   >= s.t_checkout AND s.t_checkout >= s.t_cart
        AND s.t_cart >= s.t_menu)                                   IS TRUE AS reached_order,
       s.had_payment_failure,
       s.used_preorder,
       EXTRACT(EPOCH FROM (s.t_placed - s.t_open)) / 60.0           AS minutes_to_order
FROM step_times s
WHERE s.t_open IS NOT NULL;

CREATE INDEX idx_sessions_user ON sessions (user_id, session_start);
CREATE INDEX idx_sessions_date ON sessions (session_date);

ANALYZE;
