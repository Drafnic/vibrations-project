"""Plot shaft tracking and harmonic fit residuals from marked-ring captures."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plot_shaft_cycle(output, run, frequency):
    rows = np.atleast_1d(np.genfromtxt(run/"shaft-angles.csv", delimiter=",", names=True))
    selected = rows["hz"][np.argmin(abs(rows["hz"]-frequency))]
    points = rows[rows["hz"] == selected]
    phase, angle = points["phase_deg"], points["shaft_deg"]
    t = np.deg2rad(phase)
    design = np.column_stack((np.ones(len(t)), np.cos(t), np.sin(t)))
    if len(t) < 4 or np.linalg.cond(design) > 4:
        raise ValueError("At least four well-spaced angle observations are required")
    bias, cosine, sine = np.linalg.lstsq(design, angle, rcond=None)[0]
    dense = np.linspace(0, 360, 361)
    fit = cosine*np.cos(np.deg2rad(dense))+sine*np.sin(np.deg2rad(dense))
    fig, ax = plt.subplots(figsize=(7, 2.35), layout="constrained")
    ax.plot(dense, fit, label="Harmonic fit")
    ax.scatter(phase, angle-bias, s=18, color="#a24028", label="Blue shaft marker")
    ax.set(xlabel="Flash-center phase (deg)", ylabel="Hub angle (deg)",
           xlim=(0, 360), xticks=np.arange(0, 361, 90))
    ax.grid(alpha=.22)
    ax.legend(fontsize=8)
    fig.savefig(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", nargs="*", type=Path)
    parser.add_argument("--cycle", nargs=2, metavar=("RUN", "HZ"))
    args = parser.parse_args()
    if args.cycle:
        run, frequency = args.cycle
        plot_shaft_cycle(args.output, Path(run), float(frequency))
        return
    if not args.runs:
        parser.error("Provide at least one marked-ring run")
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
