"""Plot shaft tracking and harmonic fit residuals from marked-ring captures."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(7.4, 3.0),
                             layout="constrained")
    for run in args.runs:
        rows = np.atleast_1d(np.genfromtxt(run/"shaft-response.csv", delimiter=",", names=True))
        if not len(rows):
            continue
        f = rows["hz"]
        amp = rows["command_deg"][0]
        line, = axes[0].semilogx(f, rows["shaft_to_command_ratio"], "o-",
                                 ms=3, label=f"{amp:g} deg command")
        axes[1].loglog(f, np.maximum(rows["fit_rms_deg"], 1e-5), "o-",
                       color=line.get_color(), ms=3)
    axes[0].axhline(1, color=".6", linestyle=":", linewidth=1)
    axes[0].legend(fontsize=8)
    axes[0].set_ylabel("Shaft / command")
    axes[1].set(xlabel="Drive frequency (Hz)", ylabel="Angle fit RMS (deg)")
    for ax in axes:
        ax.grid(True, which="both", alpha=.25)
    fig.savefig(args.output)


if __name__ == "__main__":
    main()
