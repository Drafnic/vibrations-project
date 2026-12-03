"""Track the orange tip bolts and beam centerline in a phase-stepped run."""
import argparse
import csv
from pathlib import Path

import cv2
import numpy as np

from collect_strobe import orange_mask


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


def stations(frame, reference_tips, half_length):
    tips = bolt_centers(frame)
    cx = np.mean(reference_tips[:, 0])
    cy = np.mean(reference_tips[:, 1])
    half_span = .5*np.diff(reference_tips[:, 0])[0]
    filtered = ridge(frame)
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
    interior = []
    for side in (-1, 1):
        cols = np.arange(round(cx+side*.75*half_span)-7,
                         round(cx+side*.75*half_span)+8)
        ys = centerline(filtered, cols, np.full(len(cols), coeff[0]), .16*half_span)
        if np.count_nonzero(np.isfinite(ys)) < 8 or np.nanstd(ys) > 2.5:
            raise ValueError("Interior centerline is unresolved")
        interior.append(float(np.nanmedian(ys)))
    mm_per_pixel = half_length * 1000 / half_span
    return (np.arctan(coeff[1]/half_span), tips[:, 1]*mm_per_pixel,
            np.array(interior)*mm_per_pixel)


def track(run, half_length):
    reference = read(run / "reference.png")
    reference_tips = bolt_centers(reference)
    angle0, tips0, inside0 = stations(reference, reference_tips, half_length)
    with (run / "frames.csv").open(newline="") as source:
        frames = list(csv.DictReader(source))
    accepted = []
    for frame in frames:
        path = run / frame["frame"]
        try:
            angle, tips, inside = stations(read(path), reference_tips, half_length)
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
    print(f"Tracked {len(accepted)} of {len(frames)} frames in {run}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--half-length", type=float, default=.15)
    args = parser.parse_args()
    track(args.run, args.half_length)
