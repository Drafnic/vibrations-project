"""Render only readable strobe captures onto a uniform frequency timeline."""
import argparse
import csv
import subprocess
from pathlib import Path

import cv2
import numpy as np

from track_beam import bolt_centers, centerline, read, ridge

FPS = 30
WIDTH, HEIGHT = 1080, 440


def approved_frames(run, reference_tips):
    with (run/"frames.csv").open(newline="") as source:
        entries = list(csv.DictReader(source))
    n = len(entries)
    accepted = {}
    span = reference_tips[1, 0]-reference_tips[0, 0]
    for entry in entries:
        path = run/entry["frame"]
        try:
            frame = read(path)
            tips = bolt_centers(frame)
            if not .92 <= (tips[1, 0]-tips[0, 0])/span <= 1.06:
                continue
            cols = np.linspace(tips[0, 0]+.10*span, tips[1, 0]-.10*span, 22).astype(int)
            expected = np.interp(cols, tips[:, 0], tips[:, 1])
            ys = centerline(ridge(frame), cols, expected, .085*span)
            if np.count_nonzero(np.isfinite(ys)) < 18:
                continue
        except ValueError:
            continue
        hz = float(entry["hz"])
        if hz not in accepted or float(entry["score"]) > float(accepted[hz]["score"]):
            accepted[hz] = entry
    print(f"Selected {len(accepted)} unique readable frequencies from {n} candidates.", flush=True)
    return accepted


def render(run, destination, seconds):
    reference = read(run/"reference.png")
    tips = bolt_centers(reference)
    frames = approved_frames(run, tips)
    if len(frames) < 2:
        raise ValueError("The run does not have enough usable frames")
    frequencies = np.array(sorted(frames))
    n_frames = max(2, round(seconds*FPS))
    playback = np.linspace(frequencies[0], frequencies[-1], n_frames)
    right = np.clip(np.searchsorted(frequencies, playback), 1, len(frequencies)-1)
    left = right-1
    nearest = np.where(playback-frequencies[left] <= frequencies[right]-playback, left, right)
    print(f"Playback: {frequencies[0]:.3f} to {frequencies[-1]:.3f} Hz "
          f"at {(playback[1]-playback[0])*FPS:.3f} Hz/s", flush=True)
    print(f"Largest interval between approved frames: {np.max(np.diff(frequencies)):.3f} Hz")
    height, width = reference.shape[:2]
    px0 = max(0, round(tips[0, 0]-.035*width))
    px1 = min(width, round(tips[1, 0]+.035*width))
    cy = tips[:, 1].mean()
    crop_height = round((px1-px0)*(HEIGHT-74)/WIDTH)
    py0 = max(0, round(cy-crop_height/2))
    py1 = min(height, py0+crop_height)
    destination.parent.mkdir(parents=True, exist_ok=True)
    encoder_args = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-n",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "fast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination)
    ]
    previous = None
    with subprocess.Popen(encoder_args, stdin=subprocess.PIPE) as encoder:
        for f, match in zip(playback, nearest):
            captured = frequencies[match]
            entry = frames[captured]
            if captured != previous:
                raw = read(run/entry["frame"])[py0:py1, px0:px1]
                light = np.percentile(cv2.cvtColor(raw, cv2.COLOR_BGR2GRAY), 94)
                gain = float(np.clip(105/max(1., light), 1., 2.0))
                crop = cv2.resize(cv2.convertScaleAbs(raw, alpha=gain), (WIDTH, HEIGHT-74),
                                  interpolation=cv2.INTER_AREA)
                previous = captured
            canvas = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            canvas[58:HEIGHT-16] = crop
            cv2.putText(canvas, f"Sweep  {f:6.2f} Hz", (23, 37),
                        cv2.FONT_HERSHEY_SIMPLEX, .84, (248, 248, 248), 2, cv2.LINE_AA)
            label = (f"Frame: {captured:.2f} Hz  |  Flash phase: "
                     f"{float(entry['phase_deg']):.0f} deg")
            cv2.putText(canvas, label, (565, 36), cv2.FONT_HERSHEY_SIMPLEX, .55,
                        (190, 202, 215), 1, cv2.LINE_AA)
            tracker = round((f-playback[0])/(playback[-1]-playback[0])*(WIDTH-1))
            cv2.line(canvas, (0, HEIGHT-5), (tracker, HEIGHT-5), (240, 204, 80), 2)
            encoder.stdin.write(canvas.tobytes())
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise RuntimeError("FFmpeg could not encode the sweep video")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=100.)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("Video duration must be positive")
    render(args.run, args.output, args.seconds)
