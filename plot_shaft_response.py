"""Plot shaft tracking and harmonic fit residuals from marked-ring captures."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def compare_angle_methods(output, run, frequency):
    from ring_marker import RingMarker
    from track_beam import bolt_centers, read, stations

    ref = read(run / "reference.png")
    tips = bolt_centers(ref)
    marker = RingMarker(ref, tips)
    with (run/"frames.csv").open(newline="") as metadata:
        rows = list(csv.DictReader(metadata))
    selected = min((float(row["hz"]) for row in rows), key=lambda f: abs(f-frequency))
    points = []
    for r in rows:
        if float(r["hz"]) != selected:
            continue
        frame = read(run/r["frame"])
        try:
            mark = marker.angle(frame)
            tangent = stations(frame, tips, .15)[0]
        except ValueError:
            continue
        points.append((float(r["phase_deg"]), np.rad2deg(mark), np.rad2deg(tangent)))
    if len(points) < 4:
        raise ValueError("At least four paired angle observations are required")
    phase, mark, tangent = np.asarray(points).T
    angle = np.deg2rad(phase)
    design = np.column_stack((np.ones(len(angle)), np.cos(angle), np.sin(angle)))
    dense = np.linspace(0, 360, 361)
    fig, ax = plt.subplots(figsize=(7, 2.35), layout="constrained")
    for values, name in ((mark, "Blue shaft marker"), (tangent, "Beam tangent")):
        bias, cosine, sine = np.linalg.lstsq(design, values, rcond=None)[0]
        fit = cosine*np.cos(np.deg2rad(dense))+sine*np.sin(np.deg2rad(dense))
        line, = ax.plot(dense, fit, label=name)
        ax.scatter(phase, values-bias, s=18, color=line.get_color())
    ax.set(xlabel="Flash-center phase (deg)", ylabel="Hub angle (deg)",
           xlim=(0, 360), xticks=np.arange(0, 361, 90))
    ax.grid(alpha=.22)
    ax.legend(fontsize=8)
    fig.savefig(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", nargs="*", type=Path)
    parser.add_argument("--comparison", nargs=2, metavar=("RUN", "HZ"))
    args = parser.parse_args()
    if args.comparison:
        run, frequency = args.comparison
        compare_angle_methods(args.output, Path(run), float(frequency))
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
