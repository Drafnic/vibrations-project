"""Generate the nominal beam FRF and optionally overlay phase-stepped data."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
from scipy.integrate import simpson
from scipy.optimize import brentq, least_squares

ROOT = Path(__file__).resolve().parent
L, B, H, R, D = .150, .001, .010, .005, .006
RHO, E, BOLT = 1240., 3e9, .00523
MASS_PER_LENGTH = RHO * B * H
I = H * B**3 / 12
a = B / 2
overlap = a * np.sqrt(R**2 - a**2) + R**2 * np.arcsin(a / R)
M = BOLT + RHO * H * (np.pi * (R**2 - (D / 2)**2) - overlap)
MU = M / (MASS_PER_LENGTH * L)
DAMPING = .01


def characteristic(z):
    return 1 / np.cosh(z) + np.cos(z) + MU*z * (
        np.tanh(z) * np.cos(z) - np.sin(z)
    )


def shape(z, xi):
    # Rearrange the hyperbolic terms to avoid subtracting large exponentials.
    s, c = np.sin(z), np.cos(z)
    e = np.exp(-z)
    denom = 1 - e**2 + 2*e*s
    ratio = (1 + e**2 + 2*e*c) / denom
    return ((s-c-e) * np.exp(z*(xi-1)) / denom
            + (1+ratio) * np.exp(-z*xi)/2
            - np.cos(z*xi) + ratio*np.sin(z*xi))


def modal_model():
    scan = np.arange(.01, 30, .02)
    roots = np.array([
        brentq(characteristic, lo, hi)
        for lo, hi in zip(scan[:-1], scan[1:])
        if characteristic(lo)*characteristic(hi) < 0
    ])[:8]
    xi = np.linspace(0, 1, 2001)
    phi = np.array([shape(z, xi)/shape(z, 1.) for z in roots])
    gamma = L * (simpson(phi*xi, x=xi, axis=1) + MU) / (
        simpson(phi**2, x=xi, axis=1) + MU
    )
    hz = roots**2/(2*np.pi*L**2) * np.sqrt(E*I/MASS_PER_LENGTH)
    sensors = np.array([[shape(z, x)/shape(z, 1.) for z in roots]
                        for x in (1., .75)])
    return hz, gamma, sensors


def response(f, hz, gamma, sensors, damping):
    f = np.atleast_1d(f)[:, None]
    modal = gamma*f**2 / (hz**2-f**2+2j*damping*hz*f)
    return modal @ sensors.T


def measured_response(path):
    """CSV columns: hz,phase_deg,hub_deg,right_tip_mm,left_tip_mm,right_075_mm,left_075_mm."""
    data = np.atleast_1d(np.genfromtxt(path, delimiter=",", names=True))
    frequencies, values = [], []
    for hz in np.unique(data["hz"]):
        rows = data[data["hz"] == hz]
        phase = np.deg2rad(rows["phase_deg"])
        fit = np.column_stack((np.ones(len(rows)), np.cos(phase), np.sin(phase)))
        if len(rows) < 4 or np.linalg.cond(fit) > 4:
            print(f"Skipping {hz:g} Hz: fewer than four well-spaced phases")
            continue
        theta = np.deg2rad(rows["hub_deg"])
        tip = (rows["right_tip_mm"]-rows["left_tip_mm"])*.5e-3 - L*theta
        inside = (rows["right_075_mm"]-rows["left_075_mm"])*.5e-3 - .75*L*theta
        _, cosine, sine = np.linalg.lstsq(
            fit, np.column_stack((theta, tip, inside)), rcond=None
        )[0]
        phasor = cosine - 1j*sine
        if abs(phasor[0]) < 1e-10:
            print(f"Skipping {hz:g} Hz: hub motion is unresolved")
            continue
        frequencies.append(hz)
        values.append(phasor[1:]/phasor[0])
    return np.array(frequencies), np.asarray(values).reshape(-1, 2)


def fit_resonance(freq, values, lo, hi):
    """Fit shared frequency and damping, with independent complex station gains."""
    mask = (freq >= lo) & (freq <= hi)
    freq, values = freq[mask], values[mask]
    if len(freq) < 7:
        raise ValueError("A fit band needs at least seven measured frequencies")
    scale = np.max(abs(values), axis=0)
    if np.any(scale == 0):
        raise ValueError("A fit band needs nonzero response at both stations")
    target = values / scale

    def residual(params):
        fn, damping = params
        pole = freq**2 / (fn**2-freq**2+2j*damping*fn*freq)
        design = np.column_stack((np.ones(len(freq)), pole))
        predicted = design @ np.linalg.lstsq(design, target, rcond=None)[0]
        error = (predicted-target).ravel()
        return np.r_[error.real, error.imag]

    guess = freq[np.argmax(np.linalg.norm(target, axis=1))]
    result = least_squares(residual, (guess, .01),
                           bounds=((lo, 1e-5), (hi, .3)))
    return result.x, np.sqrt(np.mean(result.fun**2))


def plot_response(hz, gamma, sensors, measured, output=None, repeats=None, intermediate=None):
    f = np.unique(np.r_[np.geomspace(1, 200, 2300), hz[:3]])
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(7.1, 4.05),
                             layout="constrained")
    axes[0].set_yscale("log")
    for ax in axes:
        ax.set_xscale("log")
        ax.set_xlim(1.75, 180)
        ax.grid(True, which="major", color=".86", linewidth=.75)
        ax.tick_params(labelsize=9)
        ax.set_xticks([2, 3, 5, 10, 20, 40, 80, 160],
                      labels=["2", "3", "5", "10", "20", "40", "80", "160"])
        ax.minorticks_off()
    styles = (
        (measured, "o", "Sweep"),
        (intermediate, "D", "Intermediate"),
        (repeats, "x", "Recheck"),
    )
    for k, (label, color, linestyle) in enumerate((
            ("Tip", "#215e94", "-"), ("0.75L", "#a24028", "--"))):
        nominal = response(f, hz, gamma, sensors, DAMPING)[:, k]
        axes[0].plot(f, abs(nominal)*1e3, color=color, ls=linestyle,
                     linewidth=1.3, label=label)
        phase = np.angle(nominal, deg=True)
        # Wrapped phase jumps are plotting discontinuities, not vertical trends.
        phase[1:][abs(np.diff(phase)) > 180] = np.nan
        axes[1].plot(f, phase, color=color, ls=linestyle, linewidth=1.3)
        for data, mark, _ in styles:
            if data is None:
                continue
            freq, values = data
            y = (abs(values[:, k])*1e3, np.angle(values[:, k], deg=True))
            for ax, values_at_station in zip(axes, y):
                options = {"color": color} if mark == "x" else {
                    "facecolors": color if mark == "D" else "white", "edgecolors": color
                }
                ax.scatter(freq, values_at_station, marker=mark, s=23, linewidth=.85,
                           zorder=4, **options)
    handles, labels = axes[0].get_legend_handles_labels()
    for data, mark, label in styles:
        if data is None:
            continue
        handles.append(Line2D([], [], marker=mark, color=".25", linestyle="none",
                              markerfacecolor="white" if mark == "o" else ".25",
                              markersize=4.8))
        labels.append(label)
    fig.legend(handles, labels, loc="outside upper center", fontsize=9, ncols=5,
               frameon=False)
    axes[0].set_ylabel("Flexural gain (mm/rad)", fontsize=10)
    axes[1].set(ylabel="Phase (deg)", xlabel="Drive frequency (Hz)",
                ylim=(-187, 187), yticks=[-180, -90, 0, 90, 180])
    name = "frequency-response-measured.pdf" if measured else "frequency-response.pdf"
    destination = output or ROOT / "figures" / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurements", type=Path, action="append", default=[])
    parser.add_argument("--intermediate-measurements", type=Path, action="append", default=[])
    parser.add_argument("--fit-band", nargs=2, type=float, action="append",
                        metavar=("LOW", "HIGH"), default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeat-summary", type=Path, action="append", default=[])
    args = parser.parse_args()
    hz, gamma, sensors = modal_model()
    measured = None
    if args.measurements:
        runs = [measured_response(path) for path in args.measurements]
        measured = tuple(np.concatenate(parts) for parts in zip(*runs))
        if len(measured[0]) == 0:
            parser.error("No measurements have enough valid phases")
    if args.fit_band and measured is None:
        parser.error("--fit-band requires --measurements")
    for lo, hi in args.fit_band:
        (fn, damping), error = fit_resonance(*measured, lo, hi)
        print(f"{lo:g}-{hi:g} Hz: fn={fn:.4f} Hz, damping={100*damping:.3f}%, "
              f"scaled complex residual RMS={error:.4g}")
    repeats = None
    if args.repeat_summary:
        samples = [np.atleast_1d(np.genfromtxt(path, delimiter=",", names=True))
                   for path in args.repeat_summary]
        rows = np.concatenate(samples)
        rows = rows[rows["phases"] == 8]
        gain = np.column_stack((rows["tip_gain"], rows["interior_gain"]))*1e-3
        phase = np.deg2rad(np.column_stack((rows["tip_phase_deg"], rows["interior_phase_deg"])))
        repeats = (rows["hz"], gain*np.exp(1j*phase))
    intermediate = None
    if args.intermediate_measurements:
        runs = [measured_response(path) for path in args.intermediate_measurements]
        intermediate = tuple(np.concatenate(parts) for parts in zip(*runs))
    plot_response(hz, gamma, sensors, measured, args.output, repeats, intermediate)
    print("f (Hz), participation (mm), tip gain and 0.75L gain (mm/rad) at f")
    for fn, gn, gains in zip(hz[:3], gamma[:3],
                              abs(response(hz[:3], hz, gamma, sensors, DAMPING))):
        print(f"{fn:.4f}, {gn*1e3:.4f}, {gains[0]*1e3:.2f}, {gains[1]*1e3:.2f}")
    f = np.geomspace(1, 200, 1200)
    full = response(f, hz, gamma, sensors, DAMPING)
    partial = response(f, hz[:6], gamma[:6], sensors[:, :6], DAMPING)
    print("Max six-to-eight mode gain change (mm/rad):",
          np.max(abs(full-partial), axis=0)*1e3)


if __name__ == "__main__":
    main()
