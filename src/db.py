"""
Small database helpers shared by the scripts and notebooks.

- get_engine():       a SQLAlchemy engine for the CafeHub database
- load_sql_blocks():  reads a .sql file split into named blocks
- run_query():        runs one named block and returns a pandas DataFrame

Named blocks look like this inside a .sql file:

    -- name: funnel_overall
    SELECT ...;

so a notebook can do  run_query("02_funnel.sql", "funnel_overall").
"""
import re
from functools import lru_cache

import pandas as pd
from sqlalchemy import create_engine, text

from src import config


@lru_cache(maxsize=1)
def get_engine():
    # every connection works inside the "cafehub" schema and in Indian local
    # time, so date_trunc('week', ...) and ::date give local calendar days
    return create_engine(
        config.db_url(),
        connect_args={"options": "-c search_path=cafehub -c timezone=Asia/Kolkata"},
    )


def load_sql_blocks(filename: str) -> dict[str, str]:
    """Return {block_name: sql_text} for every '-- name: xxx' block in the file."""
    sql = (config.SQL_DIR / filename).read_text(encoding="utf-8")
    blocks = {}
    # split on lines like "-- name: something"
    parts = re.split(r"^--\s*name:\s*(\w+)\s*$", sql, flags=re.MULTILINE)
    # parts = [preamble, name1, body1, name2, body2, ...]
    for name, body in zip(parts[1::2], parts[2::2]):
        blocks[name] = body.strip().rstrip(";")
    return blocks


def run_query(filename: str, name: str, **params) -> pd.DataFrame:
    """Run one named SQL block and return the result as a DataFrame."""
    sql = load_sql_blocks(filename)[name]
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def run_sql(sql: str, **params) -> pd.DataFrame:
    """Run an ad-hoc SQL string (used sparingly; prefer named blocks)."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)
