"""
Create the CafeHub database (if needed), rebuild the schema and bulk-load the
CSVs from data/raw/ with PostgreSQL COPY (much faster than row inserts).

Run:  python -m src.load_to_postgres
"""
import gzip
import time

import psycopg2

from src import config

# load order respects foreign keys (parents before children)
TABLES = ["clients", "cafeterias", "vendors", "menu_items", "users",
          "events", "orders", "order_items", "experiment_assignments"]


def connect(dbname):
    return psycopg2.connect(host=config.PG_HOST, port=config.PG_PORT, user=config.PG_USER,
                            password=config.PG_PASSWORD, dbname=dbname,
                            options="-c search_path=cafehub -c timezone=Asia/Kolkata")


def ensure_database():
    """Create the target database if it does not exist yet."""
    conn = connect("postgres")
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (config.PG_DB,))
        if cur.fetchone() is None:
            cur.execute(f'CREATE DATABASE "{config.PG_DB}"')
            print(f"Created database {config.PG_DB}")
    conn.close()


def open_csv(table):
    gz = config.DATA_RAW / f"{table}.csv.gz"
    if gz.exists():
        return gzip.open(gz, "rt", encoding="utf-8")
    return open(config.DATA_RAW / f"{table}.csv", "r", encoding="utf-8")


def main():
    ensure_database()
    conn = connect(config.PG_DB)
    with conn.cursor() as cur:
        # store timestamps in Indian local time by default for this database
        cur.execute(f'ALTER DATABASE "{config.PG_DB}" SET timezone TO \'Asia/Kolkata\'')
        print("Rebuilding schema ...")
        cur.execute((config.SQL_DIR / "00_schema.sql").read_text(encoding="utf-8"))
        for table in TABLES:
            t = time.time()
            with open_csv(table) as f:
                header = f.readline().strip()
                cur.copy_expert(f"COPY cafehub.{table} ({header}) FROM STDIN WITH (FORMAT csv, NULL '')", f)
            cur.execute(f"SELECT COUNT(*) FROM cafehub.{table}")
            print(f"  loaded {table:<24}{cur.fetchone()[0]:>12,} rows  ({time.time() - t:.1f}s)")
        print("Creating indexes and views (events_clean, sessions) ...")
        cur.execute((config.SQL_DIR / "00b_indexes_views.sql").read_text(encoding="utf-8"))
    conn.commit()
    conn.close()
    print("Load complete.")


if __name__ == "__main__":
    main()
