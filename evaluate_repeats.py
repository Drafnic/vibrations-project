"""Summarize capture yield and paired response repeats for a stepped-sine run."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np


def load(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def summarize(run, half_length):
    frames = load(run / "frames.csv")
    # The acquisition names each visit fNNN, even when its frequency repeats.
    measurements = load(run / "measurements.csv")
    visits = defaultdict(list)
    # The tracker preserves file order and saves source filenames for new runs.
    for row in measurements:
        if not row.get("frame"):
            raise ValueError("Rerun track_beam.py to include source-frame names")
        visits[row["frame"].split("_", 1)[0]].append(row)
    header = ["visit", "hz", "phases", "shaft_deg", "shaft_residual_deg",
              "tip_mm", "interior_mm", "tip_gain", "tip_phase_deg",
              "interior_gain", "interior_phase_deg",
              "tip_residual_mm", "interior_residual_mm"]
    with (run / "repeat-summary.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        for visit, rows in sorted(visits.items()):
            t = np.deg2rad([float(row["phase_deg"]) for row in rows])
            design = np.column_stack((np.ones(len(t)), np.cos(t), np.sin(t)))
            if len(t) < 4 or np.linalg.cond(design) > 4:
                continue
            z = np.array([[float(row[k]) for k in (
                "hub_deg", "right_tip_mm", "left_tip_mm",
                "right_075_mm", "left_075_mm")] for row in rows])
            z = np.column_stack((z[:, 0], (z[:, 1]-z[:, 2])/2, (z[:, 3]-z[:, 4])/2))
            fit = np.linalg.lstsq(design, z, rcond=None)[0]
            a = fit[1]-1j*fit[2]
            if abs(a[0]) < 1e-10:
                continue
            gain = a[1:]/(a[0]*np.pi/180)-half_length*1000*np.array([1, .75])
            rms = np.sqrt(np.mean((design@fit-z)**2, axis=0))
            writer.writerow([visit, rows[0]["hz"], len(rows), abs(a[0]), rms[0],
                             *abs(a[1:]), abs(gain[0]), np.angle(gain[0], deg=True),
                             abs(gain[1]), np.angle(gain[1], deg=True), *rms[1:]])
    print(f"{run} has {len(frames)} saved frames, {len(measurements)} tracked frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--half-length", type=float, default=.15)
    args = parser.parse_args()
    summarize(args.run, args.half_length)
