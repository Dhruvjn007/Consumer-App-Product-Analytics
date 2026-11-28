"""
Tiny helper so notebooks can record their headline numbers in one place.

Every notebook calls record("section", key=value, ...). The values land in
reports/key_numbers.json, which is the single source for the numbers quoted
in README.md and the reports, so nothing is typed by hand.
"""
import json

import numpy as np

from src import config

PATH = config.REPORTS / "key_numbers.json"


def _clean(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return round(float(v), 6)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v


def record(section: str, **values):
    data = json.loads(PATH.read_text()) if PATH.exists() else {}
    data.setdefault(section, {}).update({k: _clean(v) for k, v in values.items()})
    PATH.write_text(json.dumps(data, indent=2, sort_keys=True))
    return values
