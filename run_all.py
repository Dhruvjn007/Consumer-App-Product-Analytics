"""
One command to rebuild everything from scratch:

    python run_all.py              # generate -> load -> DQ -> tests -> notebooks -> extracts
    python run_all.py --skip-generate   # reuse the CSVs already in data/raw/

Notebooks are executed in place (outputs saved), so charts render on GitHub.
"""
import subprocess
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parent
NOTEBOOKS = ["01_metrics_overview", "02_funnel_analysis", "03_cohort_retention",
             "04_ab_test_preorder", "05_rca_order_drop"]


def step(title, cmd):
    print(f"\n=== {title} ===", flush=True)
    t = time.time()
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"--- done in {time.time() - t:.0f}s")


def run_notebooks():
    print("\n=== Executing notebooks ===", flush=True)
    key_numbers = ROOT / "reports" / "key_numbers.json"
    key_numbers.unlink(missing_ok=True)          # rebuilt by the notebooks
    for name in NOTEBOOKS:
        t = time.time()
        path = ROOT / "notebooks" / f"{name}.ipynb"
        nb = nbformat.read(path, as_version=4)
        NotebookClient(nb, timeout=900, kernel_name="python3",
                       resources={"metadata": {"path": str(path.parent)}}).execute()
        nbformat.write(nb, path)
        print(f"  {name}: ok ({time.time() - t:.0f}s)")


def main():
    if "--skip-generate" not in sys.argv:
        step("Generating synthetic data", ["-m", "src.generate_data"])
    step("Loading into PostgreSQL", ["-m", "src.load_to_postgres"])
    step("Data quality checks", ["-m", "src.data_quality_checks"])
    step("Unit tests (stats helpers)", ["-m", "pytest", "-q", "tests"])
    run_notebooks()
    step("Exporting Tableau extracts", ["-m", "src.export_tableau_extracts"])
    print("\nAll steps finished.")


if __name__ == "__main__":
    main()
