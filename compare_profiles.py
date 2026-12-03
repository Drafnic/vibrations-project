"""Compare a measured antisymmetric strobe profile with a predicted mode."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq

from frequency_response import characteristic, shape
from ring_marker import RingMarker
from track_beam import bolt_centers, centerline, read, ridge, stations


def compare(run, frequency, mode, half_length, output):
    with (run / "frames.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    available = np.unique([float(row["hz"]) for row in rows])
    selected = available[np.argmin(abs(available-frequency))]
    reference = read(run / "reference.png")
    tips = bolt_centers(reference)
    marker = RingMarker(reference, tips)
    angle0 = marker.angle(reference)
    cx, cy = tips.mean(axis=0)
    half_span = np.diff(tips[:, 0])[0]/2
    xi = np.linspace(.06, .96, 125)
    right_x = np.round(cx+half_span*xi).astype(int)
    left_x = np.round(cx-half_span*xi).astype(int)
    positions = np.r_[left_x,right_x]
    base = centerline(ridge(reference), positions, np.full(len(positions), cy), 26)
    phases, profiles = [], []
    for row in rows:
        if float(row["hz"]) != selected:
            continue
        frame = read(run / row["frame"])
        try:
            angle, moving_tips, _ = stations(frame, tips, half_length, marker)
        except ValueError:
            continue
        center_y = np.mean(moving_tips) * half_span / (half_length * 1000)
        profile = centerline(ridge(frame), positions, np.full(len(positions), center_y),
                             .23*half_span)-base
        left, right = np.split(profile, 2)
        flex = .5*(right-left)*half_length/half_span - half_length*xi*(angle-angle0)
        profiles.append(flex)
        phases.append(np.deg2rad(float(row["phase_deg"])))
    if len(phases) < 4:
        raise ValueError("Need at least four phases with resolved image coordinates")
    design = np.column_stack((np.ones(len(phases)), np.cos(phases), np.sin(phases)))
    if np.linalg.cond(design) > 4:
        raise ValueError("Captured flash phases are not evenly distributed")
    profiles = np.asarray(profiles)
    tracked = np.all(np.isfinite(profiles), axis=0)
    _, cosine, sine = np.linalg.lstsq(design, profiles[:, tracked], rcond=None)[0]
    z = cosine-1j*sine
    brackets = ((.1, 1.8), (3.7, 4.7), (6.9, 7.85))
    root = brentq(characteristic, *brackets[mode-1])
    predicted = shape(root, xi)
    # Align the phase of the complex measured shape with the model over
    # the visible span, then use one scalar to normalize the real profile.
    phase = np.angle(np.vdot(predicted[tracked], z))
    observed = (z*np.exp(-1j*phase)).real
    observed /= np.max(abs(observed))
    predicted /= np.max(abs(predicted))
    fig, ax = plt.subplots(figsize=(6, 2.4), layout="constrained")
    ax.plot(xi, predicted, label=f"Mode {mode} model")
    ax.plot(xi[tracked], observed, '.', ms=2.6, label=f"{selected:.2f} Hz strobe")
    ax.set(xlabel="Right half position x/L", ylabel="Normalized flexure",
           xlim=(0, 1))
    ax.axhline(0, color=".75", linewidth=.8)
    ax.legend(loc="best")
    fig.savefig(output)
    np.savetxt(output.with_suffix(".csv"), np.column_stack((xi[tracked], observed)),
               delimiter=",", header="x_over_L,normalized_flexure", comments="")
    print(f"Compared {len(phases)} phases at {selected:.3f} Hz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("frequency", type=float)
    parser.add_argument("mode", type=int, choices=(1, 2, 3))
    parser.add_argument("output", type=Path)
    parser.add_argument("--half-length", type=float, default=.15)
    args = parser.parse_args()
    compare(args.run, args.frequency, args.mode, args.half_length, args.output)
