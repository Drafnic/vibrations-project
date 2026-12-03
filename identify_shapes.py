"""Identify bending patterns from strobe images without a hub-angle estimate."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq

from frequency_response import characteristic, shape
from track_beam import bolt_centers, centerline, read, ridge


def remove_rotation(profile, x):
    """Project out the spatial line produced by rotor motion."""
    return profile - x * (x @ profile) / (x @ x)


def extract_profiles(run, half_length, visit=None):
    reference = read(run / "reference.png")
    tips = bolt_centers(reference)
    cx, cy = tips.mean(axis=0)
    half_span = (tips[1, 0] - tips[0, 0]) / 2
    xi = np.linspace(.22, .90, 83)
    cols = np.rint(cx + half_span*np.r_[-xi, xi]).astype(int)
    base_y = np.interp(cols, tips[:, 0], tips[:, 1])
    search = round(.055*half_span)
    baseline = centerline(ridge(reference), cols, base_y, search)
    groups = {}
    with (run / "frames.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            if visit is not None and row["frame"].split("_", 1)[0] != visit:
                continue
            frame = read(run / row["frame"])
            try:
                current_tips = bolt_centers(frame)
            except ValueError:
                continue
            # Track the narrow bright beam within a corridor centered between
            # the two tips. Keep a wide enough corridor for the bent profile.
            expect = np.interp(cols, current_tips[:, 0], current_tips[:, 1])
            y = centerline(ridge(frame), cols, expect, search) - baseline
            left, right = np.split(y, 2)
            antisymmetric_mm = (right-left) * (half_length*500/half_span)
            groups.setdefault(float(row["hz"]), []).append(
                (float(row["phase_deg"]), antisymmetric_mm, row["frame"])
            )
    return xi, groups


def identify(xi, entries, templates):
    if len(entries) < 6:
        return None
    phases = np.deg2rad([entry[0] for entry in entries])
    design = np.column_stack((np.ones(len(phases)), np.cos(phases), np.sin(phases)))
    profiles = np.array([entry[1] for entry in entries])
    good = np.all(np.isfinite(profiles), axis=0)
    if np.count_nonzero(good) < .65*len(xi) or np.linalg.cond(design) > 3:
        return None
    x = xi[good]
    samples = profiles[:, good]
    coeff = np.linalg.lstsq(design, samples, rcond=None)[0]
    response = remove_rotation(coeff[1] - 1j*coeff[2], x)
    modes = np.array([remove_rotation(template[good], x) for template in templates])
    unit = modes / np.linalg.norm(modes, axis=1)[:, None]
    correlation = (unit @ response)
    power = np.vdot(response, response).real
    if power < 1e-12:
        return None
    scores = abs(correlation)**2 / power
    mode_projection = abs(correlation) / np.sqrt(len(x))
    spatial_rms = np.sqrt(power / len(x))
    residual = samples - design @ coeff
    residual = np.array([remove_rotation(row, x) for row in residual])
    phase_rms = np.sqrt(np.mean(residual**2))
    return x, response, modes, correlation, scores, mode_projection, spatial_rms, phase_rms


def analyze(run, mode, half_length, band=None, visit=None):
    xi, groups = extract_profiles(run, half_length, visit)
    brackets = ((.1, 1.8), (3.7, 4.7), (6.9, 7.85))
    templates = [shape(brentq(characteristic, lo, hi), xi) for lo, hi in brackets]
    suffix = f"-{visit}" if visit else ""
    summary = run / f"shape-summary{suffix}.csv"
    results = {}
    with summary.open("w", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["hz", "phase_count", "shape_rms_mm", "phase_fit_rms_mm",
                         "mode1_mac", "mode2_mac", "mode3_mac",
                         "mode1_projection_mm", "mode2_projection_mm", "mode3_projection_mm"])
        for frequency, entries in sorted(groups.items()):
            result = identify(xi, entries, templates)
            if result is None:
                print(f"{frequency:.3f} Hz: incomplete shape reconstruction")
                continue
            *_, scores, projections, rms, residual = result
            writer.writerow([frequency, len(entries), rms, residual, *scores, *projections])
            results[frequency] = result
    if not results:
        raise ValueError("No frequency has enough usable phase-stepped images")
    k = mode-1
    candidates = [f for f in results if band is None or band[0] <= f <= band[1]]
    if not candidates:
        raise ValueError("No reconstructed profiles inside the requested band")
    frequency = max(candidates, key=lambda f: results[f][5][k])
    x, response, modes, match, scores, projections, rms, residual = results[frequency]
    print(f"{frequency:.3f} Hz: mode {mode} MAC {scores[k]:.3f}, "
          f"projected RMS {projections[k]:.3f} mm, phase fit residual {residual:.3f} mm")
    phase = np.angle(match[k])
    observed = (response*np.exp(-1j*phase)).real
    model = modes[k]*abs(match[k])/np.linalg.norm(modes[k])
    fig, ax = plt.subplots(figsize=(6.5, 2.35), layout="constrained")
    ax.plot(x, model, label=f"Predicted mode {mode}")
    ax.plot(x, observed, '.', ms=3, label=f"Strobe, {frequency:.2f} Hz")
    ax.set(xlabel="Right-half position x/L", ylabel="Projected motion (mm)")
    ax.axhline(0, color=".8", linewidth=.7)
    ax.legend()
    fig.savefig(run / f"shape-mode-{mode}{suffix}.pdf")
    np.savetxt(run / f"shape-mode-{mode}{suffix}.csv", np.column_stack((x, observed, model)),
               delimiter=",", header="x_over_L,observed_mm,model_mm", comments="")
    entries = groups[frequency]
    # Images nearest the positive and negative peak of the fitted profile.
    for name, desired in (("positive", -phase), ("negative", np.pi-phase)):
        entry = min(entries, key=lambda e: abs(np.angle(np.exp(1j*(np.deg2rad(e[0])-desired)))))
        print(f"{name} phase: {entry[0]:.1f} deg, {entry[2]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("mode", type=int, choices=(1, 2, 3))
    parser.add_argument("--half-length", type=float, default=.15)
    parser.add_argument("--band", type=float, nargs=2, metavar=("LOW", "HIGH"))
    parser.add_argument("--visit", help="Use frames from a single visit, such as f002")
    args = parser.parse_args()
    analyze(args.run, args.mode, args.half_length, args.band, args.visit)
