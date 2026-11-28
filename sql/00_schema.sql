-- =====================================================================
-- CafeHub schema (PostgreSQL). Recreated from scratch by load_to_postgres.py
-- All data is synthetic.
-- =====================================================================

DROP SCHEMA IF EXISTS cafehub CASCADE;
CREATE SCHEMA cafehub;
SET search_path TO cafehub;

-- ---------- dimension tables ----------------------------------------

CREATE TABLE clients (
    client_id        integer PRIMARY KEY,
    client_name      text        NOT NULL,
    industry         text        NOT NULL,
    city             text        NOT NULL,
    employee_count   integer     NOT NULL,
    onboarded_date   date        NOT NULL
);

CREATE TABLE cafeterias (
    cafeteria_id     integer PRIMARY KEY,
    client_id        integer     NOT NULL REFERENCES clients (client_id),
    city             text        NOT NULL,
    floor_capacity   integer,
    num_vendors      integer
);

CREATE TABLE vendors (
    vendor_id          integer PRIMARY KEY,
    cafeteria_id       integer   NOT NULL REFERENCES cafeterias (cafeteria_id),
    vendor_name        text      NOT NULL,
    cuisine            text      NOT NULL,
    avg_prep_time_min  integer,
    is_active          boolean   NOT NULL,
    offboarded_date    date
);

CREATE TABLE menu_items (
    item_id      integer PRIMARY KEY,
    vendor_id    integer        NOT NULL REFERENCES vendors (vendor_id),
    item_name    text           NOT NULL,
    category     text,
    price_inr    numeric(10, 2) NOT NULL,
    is_veg       boolean
);

CREATE TABLE users (
    user_id              integer PRIMARY KEY,
    client_id            integer     NOT NULL REFERENCES clients (client_id),
    cafeteria_id         integer     NOT NULL REFERENCES cafeterias (cafeteria_id),
    signup_ts            timestamptz NOT NULL,
    platform             text        NOT NULL,   -- android / ios / web
    acquisition_channel  text        NOT NULL,
    department           text
);

-- ---------- fact tables ----------------------------------------------

CREATE TABLE events (
    event_id     bigint PRIMARY KEY,
    user_id      integer     NOT NULL REFERENCES users (user_id),
    session_id   bigint      NOT NULL,
    event_ts     timestamptz NOT NULL,
    event_name   text        NOT NULL,
    platform     text,
    app_version  text,
    meal_slot    text
);

CREATE TABLE orders (
    order_id         bigint PRIMARY KEY,
    user_id          integer        NOT NULL REFERENCES users (user_id),
    vendor_id        integer        NOT NULL REFERENCES vendors (vendor_id),
    cafeteria_id     integer        NOT NULL REFERENCES cafeterias (cafeteria_id),
    placed_ts        timestamptz    NOT NULL,
    meal_slot        text           NOT NULL,
    order_type       text           NOT NULL,   -- order_now / pre_order
    items_count      integer        NOT NULL,
    gross_amount     numeric(10, 2) NOT NULL,
    discount_amount  numeric(10, 2) NOT NULL,
    net_amount       numeric(10, 2) NOT NULL,
    payment_method   text           NOT NULL,
    status           text           NOT NULL,   -- completed / cancelled / payment_failed
    wait_time_min    numeric(6, 1),
    rating           smallint
);

CREATE TABLE order_items (
    order_item_id  bigint PRIMARY KEY,
    order_id       bigint         NOT NULL REFERENCES orders (order_id),
    item_id        integer        NOT NULL REFERENCES menu_items (item_id),
    qty            integer        NOT NULL,
    unit_price     numeric(10, 2) NOT NULL
);

CREATE TABLE experiment_assignments (
    user_id        integer     NOT NULL REFERENCES users (user_id),
    experiment_id  text        NOT NULL,
    variant        text        NOT NULL,
    assigned_ts    timestamptz NOT NULL,
    PRIMARY KEY (user_id, experiment_id)
);
