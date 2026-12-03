"""Plot repeat visits and compare local fits in a closely sampled upper band."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from frequency_response import fit_resonance


def complex_response(rows):
    magnitude = np.column_stack((rows["tip_gain"], rows["interior_gain"]))
    degrees = np.column_stack((rows["tip_phase_deg"], rows["interior_phase_deg"]))
    return magnitude * np.exp(1j * np.deg2rad(degrees)) / 1000


def average_by_frequency(rows):
    frequency = rows["hz"]
    response = complex_response(rows)
    distinct = np.unique(frequency)
    return distinct, np.array([response[frequency == f].mean(axis=0) for f in distinct])


def report_fits(rows, bands, turn, descent_end):
    visit = np.array([int(label[1:]) for label in rows["visit"]])
    subsets = {"ascending": rows[visit <= turn],
               "descending": rows[(visit >= turn) & (visit <= descent_end)],
               "all": rows}
    for name, samples in subsets.items():
        frequency, response = average_by_frequency(samples)
        for lo, hi in bands:
            try:
                (fn, damping), error = fit_resonance(frequency, response, lo, hi)
            except ValueError as exc:
                print(f"{name} {lo:g}-{hi:g} Hz: {exc}")
                continue
            print(f"{name} {lo:g}-{hi:g} Hz: fn={fn:.3f}, damping={100*damping:.2f}%, "
                  f"scaled RMS={error:.3f}")


def plot(broad, fine, destination):
    runs = [(broad, 13, 26, [118, 125, 130, 135, 141, 150, 160])]
    if fine is not None:
        runs.append((fine, 10, 20, [129.5, 130, 130.5, 131, 131.5, 132]))
    figure, layout = plt.subplots(3, len(runs), sharex="col", sharey="row",
                                 squeeze=False, figsize=(6.9, 4.3), layout="constrained")
    for col, ((rows, usable), turn, descent_end, ticks) in enumerate(runs):
        hz = rows["hz"]
        visits = np.array([int(label[1:]) for label in rows["visit"]])
        phase = (rows["interior_phase_deg"] + 300) % 360 - 300
        axes = layout[:, col]
        for ax, values, label in zip(
            axes, (rows["shaft_deg"], rows["interior_gain"], phase),
            ("Shaft peak (deg)", "Interior gain (mm/rad)", "Interior phase (deg)")
        ):
            for mask, text, marker, color in (
                (usable & (visits <= turn), "Ascending", "o", "#2468a0"),
                (usable & (visits > turn) & (visits <= descent_end), "Descending", "s", "#b34b29"),
                (usable & (visits > descent_end), "Revisit", "^", "#27705c"),
                (~usable, "Screened out", "x", ".45"),
            ):
                if np.any(mask):
                    ax.scatter(hz[mask], values[mask], s=24, marker=marker,
                               color=color, label=text, zorder=3)
            if col == 0:
                ax.set_ylabel(label)
            ax.grid(True, color=".87")
        axes[-1].set_xlabel("Drive frequency (Hz)")
        axes[-1].set_xticks(ticks)
    layout[0, 0].legend(ncol=4 if fine is None else 2, loc="lower center",
                        bbox_to_anchor=(.5, 1), frameon=False)
    if fine is not None:
        layout[0, 1].set_title("Fine steps around the phase change", fontsize=10)
    destination.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(destination)


def load_summary(path):
    rows = np.atleast_1d(np.genfromtxt(path, delimiter=",", names=True,
                                      dtype=None, encoding="utf-8"))
    usable = ((rows["phases"] == 8) & (rows["shaft_deg"] >= 2 * rows["shaft_residual_deg"])
              & (rows["tip_residual_mm"] <= 1) & (rows["interior_residual_mm"] <= 1))
    print(f"{path.parent.name}: {usable.sum()}/{len(rows)} fitted visits accepted")
    for row, keep in zip(rows, usable):
        print(f'{row["visit"]} {row["hz"]:.2f} Hz: shaft {row["shaft_deg"]:.3f} deg, '
              f'gain {row["interior_gain"]:.0f} mm/rad, phase {row["interior_phase_deg"]:.1f} deg'
              + ("" if keep else " (screened out)"))
    return rows, usable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fine", type=Path, help="Repeat-summary CSV from the fine-step run")
    args = parser.parse_args()
    broad = load_summary(args.summary)
    report_fits(broad[0][broad[1]], [(121.9, 145.1), (117.9, 160)], 13, 26)
    fine = None
    if args.fine:
        fine = load_summary(args.fine)
        report_fits(fine[0][fine[1]], [(129.49, 132.01)], 10, 20)
        combined = np.concatenate((broad[0][broad[1]], fine[0][fine[1]]))
        frequency, response = average_by_frequency(combined)
        for lo, hi in [(121.9, 145.1), (117.9, 160)]:
            (fn, damping), error = fit_resonance(frequency, response, lo, hi)
            print(f"combined {lo:g}-{hi:g} Hz: fn={fn:.3f}, damping={100*damping:.2f}%, "
                  f"scaled RMS={error:.3f}")
    plot(broad, fine, args.output)


if __name__ == "__main__":
    main()
