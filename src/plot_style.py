"""
One consistent chart style for every figure in the project.

Colours come from a colour-blind-checked categorical palette used in FIXED
order (series 1 is always blue, series 2 always orange, ...). Sequential
heatmaps use a single blue ramp, light -> dark.
"""
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

from src import config

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
BLUE, ORANGE, AQUA, YELLOW = SERIES[:4]
GREY = "#9a9893"          # context / "everything else"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e6e5e1"
SURFACE = "#fcfcfb"

BLUES = LinearSegmentedColormap.from_list(
    "cafehub_blues", ["#f3f7fd", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"])


def apply():
    """Call once at the top of every notebook."""
    mpl.rcParams.update({
        "figure.figsize": (10, 4.8),
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "savefig.bbox": "tight",
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "axes.prop_cycle": mpl.cycler(color=SERIES),
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK_2,
        "axes.titlecolor": INK,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlepad": 12,
        "axes.labelsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.frameon": False,
        "legend.fontsize": 9,
        "lines.linewidth": 2,
        "lines.markersize": 6,
        "font.family": "DejaVu Sans",
    })


def save(fig, name):
    """Save a figure to reports/figures/<name>.png."""
    config.FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(config.FIGURES / f"{name}.png")


def subtitle(ax, text):
    """Grey one-line subtitle under the bold title."""
    ax.text(0, 1.02, text, transform=ax.transAxes, fontsize=9.5, color=INK_2, va="bottom")
