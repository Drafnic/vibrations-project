"""Record a continuous, controller-timed strobe sweep on the Windows rig."""
import argparse
import csv
import time
from pathlib import Path

import cv2
import numpy as np
import serial

from capture_preview import open_preview
from collect_strobe import capture, command, orange_mask, save

WINDOW = "Beam sweep - Esc to stop"
# Endpoints, duration (s), peak shaft command (deg), and flash-start phase (deg).
# Transitions keep the motor running and preserve the drive phase.
PLAN = (
    (2.15, 3.40, 43, .225, 315),
    (3.40, 43., 30, .45, 0),
    (43., 52., 36, .45, 0),
    (52., 121., 38, .90, 90),
    (121., 142., 47, .90, 90),
    (142., 160., 26, .90, 90),
)


def quality(sample):
    """Favor a single illuminated frame with both bolt markers present."""
    mask = orange_mask(sample)
    mid = mask.shape[1]//2
    left = cv2.countNonZero(mask[:, :mid])
    right = cv2.countNonZero(mask[:, mid:])
    if min(left, right) < 22 or max(left, right) > sample.shape[0]*sample.shape[1]*.02:
        return -1
    neutral = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    if np.count_nonzero(neutral > 30) < .008*neutral.size:
        return -1
    return min(left, right)*3 + min(np.count_nonzero(neutral > 60), neutral.size*.30)


def run_sweep(camera, port, output):
    command(port, "STOP")
    command(port, "LIGHT 1")
    ref, _ = capture(camera, port, 10, "Stationary reference", None)
    save(output/"reference.png", ref)
    print(f"Capture format: {ref.shape[1]} x {ref.shape[0]}", flush=True)
    command(port, "LIGHT 0")
    open_preview(WINDOW, cv2.resize(ref, (1100, 620)), None)
    start_time = time.monotonic()
    with (output/"frames.csv").open("w", newline="") as meta:
        writer = csv.writer(meta)
        writer.writerow(["time_s", "hz", "command_deg", "phase_deg", "frame", "score"])
        count = 0
        started = False
        for start, end, duration, amplitude, phase in PLAN:
            width = min(1., 45/end)
            spec = f"SET {amplitude} {start} {phase} 0 {width:.3f} 1 {end} {duration}"
            command(port, spec)
            if not started:
                command(port, "START")
                started = True
            last_poll = -1
            deadline = time.monotonic()+duration+6
            next_save = time.monotonic()+.5
            state = None
            best = None
            best_score = -1
            finished = False
            print(f"Sweeping {start:g} to {end:g} Hz", flush=True)
            while not finished:
                now = time.monotonic()
                if now >= last_poll+.18:
                    state = command(port, "PING")
                    last_poll = now
                    if not state["running"]:
                        raise RuntimeError("Controller stopped during the sweep")
                    finished = state["liveFrequency"] >= end-.025
                if now > deadline:
                    raise RuntimeError(f"Sweep did not reach {end:g} Hz")
                ok, frame = camera.read()
                if not ok:
                    raise RuntimeError("Capture card stopped returning frames")
                freq = state["liveFrequency"]
                score = quality(frame[::3, ::3])
                if score > best_score:
                    best = (frame, freq, now-start_time)
                    best_score = score
                if now >= next_save or finished:
                    if best is not None:
                        selected, f, t = best
                        file = f"frame-{count:05d}.jpg"
                        if not cv2.imwrite(str(output/file), selected, [cv2.IMWRITE_JPEG_QUALITY, 94]):
                            raise OSError(f"Could not write {file}")
                        writer.writerow([f"{t:.3f}", f"{f:.6f}", amplitude, phase, file, best_score])
                        meta.flush()
                        count += 1
                    best, best_score = None, -1
                    next_save = now+(.70 if freq < 4 else .42)
                if score >= 0:
                    display = cv2.resize(frame, (1100, 620))
                    cv2.putText(display, f"Continuous sweep  |  {freq:6.2f} Hz",
                                (20, 46), cv2.FONT_HERSHEY_SIMPLEX, 1,
                                (100, 255, 255), 2, cv2.LINE_AA)
                    cv2.imshow(WINDOW, display)
                if cv2.waitKey(1) & 255 == 27:
                    raise KeyboardInterrupt
        print(f"Saved {count} candidate frames", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", default="COM10")
    parser.add_argument("--camera", type=int, default=0)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    camera = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not camera.isOpened():
        raise RuntimeError("Could not open the USB capture card")
    try:
        camera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 2560)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 1440)
        camera.set(cv2.CAP_PROP_FPS, 30)
        with serial.Serial(args.port, 115200, timeout=.35) as port:
            try:
                run_sweep(camera, port, args.output)
            finally:
                print("Controller stopped:", not command(port, "STOP")["running"], flush=True)
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
