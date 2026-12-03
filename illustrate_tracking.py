"""Plot the actual camera features used in displacement and shaft-angle tracking."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ring_marker import RingMarker
from track_beam import bolt_centers, centerline, read, ridge

CYAN = "#5cf1ff"
GOLD = "#ffda66"
INK = "#11262e"


def lab(ax, text, point, at, color):
    ax.annotate(text, xy=point, xytext=at, color=color, fontsize=9,
                ha="center", va="center",
                bbox={"facecolor": INK, "edgecolor": "none", "alpha": .91, "pad": 2.7},
                arrowprops={"arrowstyle": "-", "color": color, "lw": 1.1})


def samples(frame, tips0, marker):
    center = tips0[:, 0].mean()
    half_span = (tips0[1, 0]-tips0[0, 0])/2
    filtered = ridge(frame)
    result = []
    for side in (-1, 1):
        cols = np.arange(round(center+side*.75*half_span)-7,
                         round(center+side*.75*half_span)+8)
        rows = centerline(filtered, cols, np.full(len(cols), marker.center[1]),
                          .16*half_span)
        result.append((cols, rows))
    return result


def illustrate(run, filename, output, shaft_center):
    reference = read(run/"reference.png")
    frame = read(run/filename)
    tips0 = bolt_centers(reference)
    tips = bolt_centers(frame)
    marker = RingMarker(reference, tips0, shaft_center)
    marker_at, _ = marker.locate(frame)
    stripes = samples(frame, tips0, marker)
    reference_stripes = samples(reference, tips0, marker)
    rgb = frame[:, :, ::-1]
    y = marker.center[1]

    fig, ax = plt.subplots(figsize=(8.0, 2.18), layout="constrained")
    ax.imshow(rgb)
    ax.set(xlim=(0, frame.shape[1]), ylim=(y+300, y-300))
    for i, (x, py) in enumerate(tips):
        ax.scatter(x, py, facecolors="none", edgecolors=GOLD, s=48, linewidths=1.4)
        lab(ax, ("Left bolt centroid", "Right bolt centroid")[i], (x, py),
            (x+200 if i == 0 else x-180, y-210), GOLD)
    for i, (cols, rows) in enumerate(stripes):
        x, py = cols.mean(), np.nanmedian(rows)
        ax.plot(cols, rows, ".", ms=3, color=CYAN)
        ax.axvline(x, color=CYAN, ls=":", lw=.8, alpha=.75)
        lab(ax, ("Left interior station", "Right interior station")[i], (x, py),
            (x-25 if i == 0 else x+25, y+185), CYAN)
    ax.set_axis_off()
    fig.savefig(output/"image-tracking-stations.pdf")
    plt.close(fig)

    fig, (ax, beam) = plt.subplots(1, 2, figsize=(8.0, 2.85),
                                  gridspec_kw={"width_ratios": [1, 1.1]},
                                  layout="constrained")
    cx, cy = marker.center
    ax.imshow(rgb)
    ax.set(xlim=(cx-263, cx+267), ylim=(cy+294, cy-244))
    ax.plot([cx, marker_at[0]], [cy, marker_at[1]], color=CYAN, lw=1.25)
    ax.plot([cx, marker.reference[0]], [cy, marker.reference[1]], color=GOLD,
            lw=1.05, ls="--")
    ax.scatter(*marker.center, color="#ffffff", s=15, zorder=5)
    ax.scatter(*marker_at, edgecolors=CYAN, facecolors="none", s=35, zorder=6)
    lab(ax, "Shaft center", (cx, cy), (cx-105, cy-85), "white")
    lab(ax, "Stripe centroid", marker_at, (cx+122, cy+172), CYAN)
    ax.text(cx, cy+275, "Dashed ray: stationary reference", color=GOLD,
            fontsize=8.2, ha="center", va="center",
            bbox={"facecolor": INK, "edgecolor": "none", "alpha": .91, "pad": 2})
    ax.set_title("Shaft angle", fontsize=10)
    ax.set_axis_off()

    cols, rows = stripes[1]
    _, rows0 = reference_stripes[1]
    x = cols.mean()
    py, py0 = np.nanmedian(rows), np.nanmedian(rows0)
    beam.imshow(rgb)
    beam.set(xlim=(x-64, x+65), ylim=(max(py, py0)+34, min(py, py0)-30),
             aspect="equal")
    beam.axvspan(cols[0]-.5, cols[-1]+.5, color=CYAN, alpha=.17)
    beam.axhline(py, linestyle="-", color=CYAN, lw=.9)
    beam.axhline(py0, linestyle="--", color=GOLD, lw=.9)
    beam.plot(cols, rows, ".", color=CYAN, ms=3)
    beam.annotate("", xy=(x+41, py), xytext=(x+41, py0),
                  arrowprops={"arrowstyle": "<->", "color": "white", "lw": 1.15})
    lab(beam, "Tracked ridge", (x, py), (x-28, py-19), CYAN)
    lab(beam, "Reference row", (x+25, py0), (x+22, py0+21), GOLD)
    beam.set_title("Right interior station", fontsize=10)
    beam.set_axis_off()
    fig.savefig(output/"image-tracking-detail.pdf")
    plt.close(fig)
    print(f"Sample shaft angle relative to reference: {np.rad2deg(marker.angle(frame)):.3f} deg")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("frame")
    parser.add_argument("output", type=Path)
    parser.add_argument("--shaft-center", type=float, nargs=2)
    args = parser.parse_args()
    illustrate(args.run, args.frame, args.output, args.shaft_center)
