"""Track the orange tip bolts and beam centerline in a phase-stepped run."""
import argparse
import csv
from pathlib import Path

import cv2
import numpy as np

from collect_strobe import orange_mask
from ring_marker import RingMarker


def read(path):
    frame = cv2.imread(str(path))
    if frame is None:
        raise ValueError(f"Unreadable frame: {path}")
    return frame


def bolt_centers(frame):
    _, _, stats, centers = cv2.connectedComponentsWithStats(orange_mask(frame))
    height, width = frame.shape[:2]
    mid = width / 2
    found = []
    for low, high in ((0, mid), (mid, width)):
        candidates = [i for i in range(1, len(stats))
                      if low < centers[i, 0] < high
                      and .10*height < centers[i, 1] < .90*height
                      and 60 < stats[i, cv2.CC_STAT_AREA] < .02*height*width
                      and .28 < stats[i, cv2.CC_STAT_WIDTH]
                      / stats[i, cv2.CC_STAT_HEIGHT] < 3.5]
        if not candidates:
            raise ValueError("Both orange bolt heads must be visible")
        found.append(centers[max(candidates, key=lambda i: stats[i, cv2.CC_STAT_AREA])])
    return np.array(found)


def ridge(frame):
    # The beam is pale pink against the dark base and brown tape.
    blue = frame[:, :, 0].astype(np.float32)
    return cv2.GaussianBlur(blue, (0, 0), 1.0) - cv2.GaussianBlur(blue, (0, 0), 5.)


def centerline(filtered, xs, expect, search):
    ys = []
    for x, predicted in zip(xs, expect):
        segment = filtered[:, x]
        lo = max(2, int(predicted-search))
        hi = min(len(segment)-2, int(predicted+search)+1)
        peak = lo + np.argmax(segment[lo:hi])
        if segment[peak] < 2.5:
            ys.append(np.nan)
            continue
        a, b, c = segment[peak-1:peak+2]
        offset = .5*(a-c)/(a-2*b+c) if a-2*b+c != 0 else 0
        ys.append(peak+offset)
    return np.array(ys)


def stations(frame, reference_tips, half_length, marker=None):
    tips = bolt_centers(frame)
    cx = np.mean(reference_tips[:, 0])
    cy = np.mean(reference_tips[:, 1])
    half_span = .5*np.diff(reference_tips[:, 0])[0]
    filtered = ridge(frame)
    if marker is not None:
        angle = marker.angle(frame)
        hub_y = marker.center[1]
    else:
        # Extrapolate the tangent at the hub. Model the leading flexural
        # curvature independently on each side and omit the center fastener.
        distance = np.arange(.040*half_span, .126*half_span, 2)
        x = np.round(cx + np.r_[-distance, distance]).astype(int)
        r = (x-cx)/half_span
        near_hub = centerline(filtered, x, np.full(len(x), cy), 34)
        ok = np.isfinite(near_hub)
        if np.count_nonzero(ok & (r < 0)) < 12 or np.count_nonzero(ok & (r > 0)) < 12:
            raise ValueError("Hub tangent is unresolved")
        fit = np.column_stack((np.ones_like(r), r, r**2*(r < 0), r**2*(r > 0)))
        coeff = np.linalg.lstsq(fit[ok], near_hub[ok], rcond=None)[0]
        residual = near_hub[ok]-fit[ok]@coeff
        if np.sqrt(np.mean(residual**2)) > 1.7:
            raise ValueError("Hub tangent fit has excessive residual")
        angle = np.arctan(coeff[1]/half_span)
        hub_y = coeff[0]
    interior = []
    for side in (-1, 1):
        cols = np.arange(round(cx+side*.75*half_span)-7,
                         round(cx+side*.75*half_span)+8)
        ys = centerline(filtered, cols, np.full(len(cols), hub_y), .16*half_span)
        if np.count_nonzero(np.isfinite(ys)) < 8 or np.nanstd(ys) > 2.5:
            raise ValueError("Interior centerline is unresolved")
        interior.append(float(np.nanmedian(ys)))
    mm_per_pixel = half_length * 1000 / half_span
    return (angle, tips[:, 1]*mm_per_pixel,
            np.array(interior)*mm_per_pixel)


def write_diagnostics(run, rows, half_length):
    groups = {}
    for row in rows:
        groups.setdefault(float(row[0]), []).append(row[1:])
    headers = ["hz", "phase_count", "hub_amplitude_deg", "hub_fit_rms_deg",
               "tip_amplitude_mm", "interior_amplitude_mm", "tip_fit_rms_mm",
               "interior_fit_rms_mm", "tip_gain_mm_per_rad", "tip_phase_deg",
               "interior_gain_mm_per_rad", "interior_phase_deg"]
    with (run / "diagnostics.csv").open("w", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(headers)
        for f, group in sorted(groups.items()):
            phase, angle, right, left, inside_right, inside_left = np.array(group, float).T
            if len(phase) < 4:
                continue
            psi = np.deg2rad(phase)
            design = np.column_stack((np.ones(len(phase)), np.cos(psi), np.sin(psi)))
            if np.linalg.cond(design) > 4:
                continue
            samples = np.column_stack((angle, (right-left)/2, (inside_right-inside_left)/2))
            coeffs = np.linalg.lstsq(design, samples, rcond=None)[0]
            zero, cosine, sine = coeffs
            values = cosine-1j*sine
            amplitudes = abs(values)
            rms = np.sqrt(np.mean((design@coeffs-samples)**2, axis=0))
            if amplitudes[0] <= 1e-6:
                continue
            gain = values[1:]/(values[0]*np.pi/180) - 1000*half_length*np.array([1, .75])
            writer.writerow([f, len(phase), amplitudes[0], rms[0],
                             *amplitudes[1:], *rms[1:],
                             abs(gain[0]), np.angle(gain[0], deg=True),
                             abs(gain[1]), np.angle(gain[1], deg=True)])


def write_shaft_diagnostics(run, marker, frames):
    groups = {}
    with (run / "shaft-angles.csv").open("w", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["hz", "command_deg", "phase_deg", "shaft_deg", "frame"])
        for frame in frames:
            try:
                angle = np.rad2deg(marker.angle(read(run / frame["frame"])))
            except ValueError:
                continue
            f, command, phase = [float(frame[k]) for k in ("hz", "command_deg", "phase_deg")]
            writer.writerow([f, command, phase, angle, frame["frame"]])
            groups.setdefault((f, command), []).append((phase, angle))
    with (run / "shaft-response.csv").open("w", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["hz", "command_deg", "phase_count", "shaft_amplitude_deg",
                         "shaft_to_command_ratio", "phase_vs_command_deg", "fit_rms_deg"])
        for (f, command), group in sorted(groups.items()):
            phase, angle = np.array(group).T
            psi = np.deg2rad(phase)
            fit = np.column_stack((np.ones(len(psi)), np.cos(psi), np.sin(psi)))
            if len(psi) < 4 or np.linalg.cond(fit) > 4:
                continue
            offset, cosine, sine = np.linalg.lstsq(fit, angle, rcond=None)[0]
            z = cosine-1j*sine
            residual = np.std(fit @ [offset, cosine, sine] - angle)
            writer.writerow([f, command, len(psi), abs(z), abs(z)/command,
                             np.angle(1j*z, deg=True), residual])


def track(run, half_length, angle_source="tangent"):
    reference = read(run / "reference.png")
    reference_tips = bolt_centers(reference)
    marker = RingMarker(reference, reference_tips) if angle_source == "ring" else None
    if marker is not None:
        print(f"Blue marker radius: {np.linalg.norm(marker.reference_vector):.1f} pixels")
    angle0, tips0, inside0 = stations(reference, reference_tips, half_length, marker)
    with (run / "frames.csv").open(newline="") as source:
        frames = list(csv.DictReader(source))
    if marker is not None:
        write_shaft_diagnostics(run, marker, frames)
    accepted = []
    for frame in frames:
        path = run / frame["frame"]
        try:
            angle, tips, inside = stations(read(path), reference_tips, half_length, marker)
        except ValueError as error:
            print(f"{path.name}: {error}")
            continue
        left, right = tips-tips0
        left_inside, right_inside = inside-inside0
        accepted.append((frame["hz"], frame["phase_deg"], np.rad2deg(angle-angle0),
                         right, left, right_inside, left_inside))
    with (run / "measurements.csv").open("w", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["hz", "phase_deg", "hub_deg", "right_tip_mm", "left_tip_mm",
                         "right_075_mm", "left_075_mm"])
        writer.writerows(accepted)
    write_diagnostics(run, accepted, half_length)
    print(f"Tracked {len(accepted)} of {len(frames)} frames in {run}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--half-length", type=float, default=.15)
    parser.add_argument("--angle-source", choices=("tangent", "ring"), default="tangent")
    args = parser.parse_args()
    track(args.run, args.half_length, args.angle_source)
