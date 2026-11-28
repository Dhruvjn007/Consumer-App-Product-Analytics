"""
Data quality checks on the loaded CafeHub database.

Each check runs a SQL query and records PASS / WARN / FAIL plus the evidence.
Duplicate events are expected (the SDK retries requests) and are handled by
the events_clean view, so they are reported as WARN (handled), not FAIL.

Writes the summary to reports/data_quality_summary.md

Run:  python -m src.data_quality_checks
"""
from src import config
from src.db import run_sql

TABLE_PKS = {
    "clients": "client_id", "cafeterias": "cafeteria_id", "vendors": "vendor_id",
    "menu_items": "item_id", "users": "user_id", "events": "event_id",
    "orders": "order_id", "order_items": "order_item_id",
    "experiment_assignments": "user_id, experiment_id",
}

# (child table, child column, parent table, parent column)
FOREIGN_KEYS = [
    ("cafeterias", "client_id", "clients", "client_id"),
    ("vendors", "cafeteria_id", "cafeterias", "cafeteria_id"),
    ("menu_items", "vendor_id", "vendors", "vendor_id"),
    ("users", "client_id", "clients", "client_id"),
    ("users", "cafeteria_id", "cafeterias", "cafeteria_id"),
    ("events", "user_id", "users", "user_id"),
    ("orders", "user_id", "users", "user_id"),
    ("orders", "vendor_id", "vendors", "vendor_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "item_id", "menu_items", "item_id"),
    ("experiment_assignments", "user_id", "users", "user_id"),
]

CRITICAL_COLUMNS = {
    "users": ["signup_ts", "platform", "acquisition_channel"],
    "events": ["user_id", "session_id", "event_ts", "event_name"],
    "orders": ["user_id", "vendor_id", "placed_ts", "status", "net_amount", "payment_method"],
}


def scalar(sql):
    return run_sql(sql).iloc[0, 0]


def main():
    results = []   # (section, check, status, detail)

    # 1. row counts and primary key uniqueness
    for table, pk in TABLE_PKS.items():
        n = scalar(f"SELECT COUNT(*) FROM {table}")
        distinct = scalar(f"SELECT COUNT(*) FROM (SELECT DISTINCT {pk} FROM {table}) t")
        status = "PASS" if n == distinct else "FAIL"
        results.append(("Row counts & PK uniqueness", table, status, f"{n:,} rows, {distinct:,} distinct keys"))

    # 2. foreign key orphans
    for child, ccol, parent, pcol in FOREIGN_KEYS:
        orphans = scalar(f"""SELECT COUNT(*) FROM {child} c
                             LEFT JOIN {parent} p ON c.{ccol} = p.{pcol}
                             WHERE p.{pcol} IS NULL""")
        results.append(("Foreign key orphans", f"{child}.{ccol} -> {parent}", "PASS" if orphans == 0 else "FAIL",
                        f"{orphans:,} orphan rows"))

    # 3. duplicate events (same session, name, timestamp)
    n_events = scalar("SELECT COUNT(*) FROM events")
    n_clean = scalar("SELECT COUNT(*) FROM events_clean")
    dups = n_events - n_clean
    results.append(("Duplicate events", "events vs events_clean", "WARN (handled)" if dups else "PASS",
                    f"{dups:,} duplicate events ({dups / n_events:.2%}) removed in view events_clean "
                    f"({n_clean:,} clean events)"))

    # 4. nulls in critical columns
    for table, cols in CRITICAL_COLUMNS.items():
        for col in cols:
            nulls = scalar(f"SELECT COUNT(*) FROM {table} WHERE {col} IS NULL")
            results.append(("Nulls in critical columns", f"{table}.{col}", "PASS" if nulls == 0 else "FAIL",
                            f"{nulls:,} nulls"))
    # ratings are optional: report the share, not a failure
    r = run_sql("""SELECT COUNT(*) FILTER (WHERE rating IS NULL) AS null_ratings, COUNT(*) AS completed
                   FROM orders WHERE status = 'completed'""").iloc[0]
    results.append(("Nulls in critical columns", "orders.rating (optional)", "INFO",
                    f"{r.null_ratings:,} of {r.completed:,} completed orders unrated "
                    f"({r.null_ratings / r.completed:.1%}); treated as 'no rating', excluded from rating averages"))
    wt = scalar("SELECT COUNT(*) FROM orders WHERE status = 'completed' AND wait_time_min IS NULL")
    results.append(("Nulls in critical columns", "orders.wait_time_min (completed orders)",
                    "PASS" if wt == 0 else "FAIL", f"{wt:,} completed orders without wait time"))

    # 5. orders before the user's signup
    early = scalar("""SELECT COUNT(*) FROM orders o JOIN users u USING (user_id)
                      WHERE o.placed_ts < u.signup_ts""")
    results.append(("Business rules", "orders placed before signup", "PASS" if early == 0 else "FAIL",
                    f"{early:,} orders"))
    early_ev = scalar("""SELECT COUNT(*) FROM events_clean e JOIN users u USING (user_id)
                         WHERE e.event_ts < u.signup_ts""")
    results.append(("Business rules", "events before signup", "PASS" if early_ev == 0 else "FAIL",
                    f"{early_ev:,} events"))

    # 6. amounts reconcile
    bad_net = scalar("SELECT COUNT(*) FROM orders WHERE net_amount <> gross_amount - discount_amount")
    results.append(("Business rules", "net_amount = gross_amount - discount_amount",
                    "PASS" if bad_net == 0 else "FAIL", f"{bad_net:,} mismatched orders"))
    bad_gross = scalar("""SELECT COUNT(*) FROM orders o
                          JOIN (SELECT order_id, SUM(qty * unit_price) AS s FROM order_items GROUP BY 1) i
                          USING (order_id) WHERE o.gross_amount <> i.s""")
    results.append(("Business rules", "gross_amount = sum(order_items)", "PASS" if bad_gross == 0 else "FAIL",
                    f"{bad_gross:,} mismatched orders"))
    neg = scalar("SELECT COUNT(*) FROM orders WHERE net_amount < 0 OR discount_amount < 0")
    results.append(("Business rules", "no negative amounts", "PASS" if neg == 0 else "FAIL", f"{neg:,} orders"))

    # 7. experiment assignment uniqueness
    multi = scalar("""SELECT COUNT(*) FROM (SELECT user_id FROM experiment_assignments
                      GROUP BY user_id, experiment_id HAVING COUNT(DISTINCT variant) > 1) t""")
    results.append(("Experiment", "one variant per user", "PASS" if multi == 0 else "FAIL",
                    f"{multi:,} users with >1 variant"))
    split = run_sql("SELECT variant, COUNT(*) AS n FROM experiment_assignments GROUP BY 1 ORDER BY 1")
    results.append(("Experiment", "assignment counts", "INFO",
                    ", ".join(f"{v}: {n:,}" for v, n in split.values)))

    # ---- write the report ----------------------------------------------------
    lines = ["# Data quality summary", "",
             "Generated by `src/data_quality_checks.py` against the loaded PostgreSQL database. "
             "All data is synthetic.", ""]
    n_fail = sum(1 for r in results if r[2] == "FAIL")
    lines += [f"**Result: {len(results)} checks, {n_fail} failures.** "
              "Duplicate events are expected SDK retries and are removed in the `events_clean` view, "
              "which every analysis uses.", ""]
    section = None
    for sec, check, status, detail in results:
        if sec != section:
            lines += ["", f"## {sec}", "", "| Check | Status | Detail |", "|---|---|---|"]
            section = sec
        lines.append(f"| {check} | {status} | {detail} |")
    out = config.REPORTS / "data_quality_summary.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    for sec, check, status, detail in results:
        print(f"[{status:^14}] {sec}: {check} - {detail}")
    print(f"\n{len(results)} checks, {n_fail} failures. Report: {out}")
    if n_fail:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
