"""Plot the measured mode-shape projection in each sweep band."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--series", nargs=3, action="append", required=True,
                        metavar=("MODE", "LABEL", "RUN"))
    args = parser.parse_args()
    fig, axes = plt.subplots(1, 3, figsize=(8, 2.6), layout="constrained")
    bands = ((2.55, 2.83), (44., 50.), (124., 160.))
    for j, label, folder in args.series:
        mode = int(j)
        ax = axes[mode-1]
        data = np.atleast_1d(np.genfromtxt(Path(folder) / "shape-summary.csv",
                                          delimiter=",", names=True))
        lo, hi = bands[mode-1]
        rows = data[(data["hz"] >= lo) & (data["hz"] <= hi)]
        if len(rows):
            ax.plot(rows["hz"], rows[f"mode{mode}_projection_mm"], "o-",
                    markersize=3, linewidth=1.1, label=label)
    for j, (ax, (lo, hi)) in enumerate(zip(axes, bands), start=1):
        ax.set(xlabel="Drive frequency (Hz)", title=f"Mode {j}", ylim=(0, None),
               xlim=(lo, hi))
        ax.grid(alpha=.22)
        ax.legend(fontsize=8, loc="best")
    axes[0].set_ylabel("Mode projection (mm RMS)")
    fig.savefig(args.output)


if __name__ == "__main__":
    main()
