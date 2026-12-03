"""Combine three measured mode profiles with their corresponding raw frames."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import cv2

from track_beam import read


def match_brightness(photo):
    """Apply one gain and offset per frame for display only."""
    luminance = cv2.cvtColor(photo, cv2.COLOR_RGB2GRAY)
    low, high = np.percentile(luminance, [15, 98])
    if high <= low:
        return photo
    gain = (184.-65.) / (high-low)
    return np.clip(gain*(photo.astype(np.float32)-low)+65., 0, 255).astype(np.uint8)


def plot(output, modes):
    fig = plt.figure(figsize=(7.1, 2.78), layout="constrained")
    grid = fig.add_gridspec(2, 3, height_ratios=[1.40, .66])
    axes = []
    for n, (csv_path, image_path, frequency) in enumerate(modes, 1):
        data = np.genfromtxt(csv_path, names=True, delimiter=",")
        frame = read(Path(image_path))
        height, width = frame.shape[:2]
        photo = frame[round(.29*height):round(.76*height),
                      round(.005*width):round(.925*width), ::-1]
        ax = fig.add_subplot(grid[0, n-1], sharex=axes[0] if axes else None,
                             sharey=axes[0] if axes else None)
        axes.append(ax)
        ax.plot(data["x_over_L"], data["model_mm"], color="#215e94",
                linewidth=1.45, label="Predicted", zorder=4)
        ax.scatter(data["x_over_L"], data["observed_mm"], s=5,
                   color="#a24028", label="Measured", zorder=3)
        ax.axhline(0, lw=.75, color=".73")
        ax.set_title(f"Mode {n} · {frequency} Hz", fontsize=10, pad=5)
        ax.set(xlim=(.20, .92), xticks=[.2, .4, .6, .8])
        ax.tick_params(labelsize=9)
        ax.grid(alpha=.18)
        if n != 1:
            ax.tick_params(labelleft=False)
        image_ax = fig.add_subplot(grid[1, n-1])
        image_ax.imshow(match_brightness(photo), interpolation="antialiased")
        image_ax.set_axis_off()
    axes[0].set_ylabel("Projected motion (mm)", fontsize=9.5)
    axes[1].set_xlabel("Right-half position x/L", fontsize=9.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, fontsize=9, frameon=False, ncols=2,
               loc="outside upper center")
    fig.savefig(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", nargs=3, action="append", required=True,
                        metavar=("PROFILE_CSV", "FRAME", "FREQUENCY_HZ"))
    args = parser.parse_args()
    if len(args.mode) != 3:
        parser.error("Supply one profile, frame and frequency for each of the three modes")
    plot(args.output, args.mode)
