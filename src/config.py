"""
Central configuration for the CafeHub analytics project.

Everything that controls the simulation (dates, seed, scale) and the database
connection lives here, so every other script imports the same values.
"""
from pathlib import Path
import os
from datetime import date

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
DATA_TABLEAU = ROOT / "data" / "tableau"
SQL_DIR = ROOT / "sql"
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"

# ---------------------------------------------------------------------------
# Reproducibility
# ---------------------------------------------------------------------------
SEED = 42

# ---------------------------------------------------------------------------
# Simulation window: 25 full weeks, Monday 5 Jan 2026 to Sunday 28 Jun 2026
# ---------------------------------------------------------------------------
START_DATE = date(2026, 1, 5)
END_DATE = date(2026, 6, 28)

# Public holidays with very low cafeteria traffic (realistic noise)
HOLIDAYS = {
    date(2026, 3, 4): "Holi",
    date(2026, 4, 3): "Good Friday",
}

# ---------------------------------------------------------------------------
# Scale knobs (tune these to make the data bigger or smaller)
# ---------------------------------------------------------------------------
TARGET_USERS = 15_000

# ---------------------------------------------------------------------------
# Planted scenario dates
# ---------------------------------------------------------------------------
EXPERIMENT_ID = "exp_preorder_lunch"
EXPERIMENT_START = date(2026, 4, 6)
EXPERIMENT_END = date(2026, 5, 3)          # inclusive (4 full weeks)

IOS_BAD_RELEASE = date(2026, 5, 18)        # iOS 4.2.0 breaks UPI payments
IOS_FIX_RELEASE = date(2026, 5, 25)        # iOS 4.2.1 fixes it
VENDOR_OFFBOARD_DATE = date(2026, 5, 18)   # red herring: small vendor leaves

# Lunch rush window (minutes after midnight): 12:45 to 13:30
LUNCH_RUSH_START_MIN = 12 * 60 + 45
LUNCH_RUSH_END_MIN = 13 * 60 + 30

# ---------------------------------------------------------------------------
# Database connection (read from .env, never hard-coded)
# ---------------------------------------------------------------------------
load_dotenv(ROOT / ".env")

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_DB = os.getenv("PG_DB", "cafehub")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "")


def db_url(database: str | None = None):
    """SQLAlchemy connection URL for the given database (default: PG_DB).
    URL.create escapes special characters in the password safely."""
    from sqlalchemy.engine import URL
    return URL.create("postgresql+psycopg2", username=PG_USER, password=PG_PASSWORD,
                      host=PG_HOST, port=int(PG_PORT), database=database or PG_DB)
