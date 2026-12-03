# SKR Pico vibration controller

The firmware drives the onboard X-axis TMC2209 and switches the HE output for the strobe. The browser panel talks directly to the controller over USB. It needs desktop Chrome or Edge.

## Load and run

1. With the motor supply off, confirm that the X motor has clearance on both sides of its starting position. The firmware uses that position as its center on every start. It has no homing or travel feedback.
2. HE is a switched board-supply output. Use an LED module rated for that supply or an appropriately current-limited LED circuit. A bare LED directly across HE can be damaged even by a short pulse.
3. Enter the SKR Pico's USB bootloader using the BOOT jumper and reset, following the [BTT instructions](https://github.com/bigtreetech/docs/blob/master/docs/SKR%20Pico.md). Copy `firmware/VibrationController.uf2` to the RP2040 boot drive, remove the BOOT jumper, and reset to boot normally.
4. From this project directory, run `python -m http.server 8765 --bind 127.0.0.1 --directory web`. Open [the panel](http://localhost:8765) in Chrome or Edge, click **Connect USB**, and select the board. Windows detected the flashed Pico as COM10. The port number may change if you reconnect it.
5. Power the motor supply, start with the defaults, and click **Start motion**. The panel sends valid changes as you edit. You can change all settings while running. Frequency changes preserve the current phase, and amplitude changes ramp to the new value over about 100 ms. Changing sweep settings starts a new sweep from the selected start frequency. A frequency change reschedules pending flashes from the next eligible phase crossing.

The driver runs in TMC2209 SpreadCycle mode for faster current regulation at high speeds and uses 16 microsteps per full step. The firmware sets the X driver run current to the maximum programmable setting (IRUN 31), nominally 1.77 A RMS per phase or 2.50 A peak with 0.11-ohm sense resistors. This exceeds the 1.4 A continuous-duty design guideline for the TMC2209. The standstill current setting remains IHOLD 4. Confirm that the current suits your motor before running.

## Timing

Commanded displacement follows amplitude times sine of phase. Amplitude is center-to-peak in motor-shaft degrees. The firmware assumes a 1.8° motor and rounds to the nearest 0.1125° microstep. Phase 0° is the rising center crossing, 90° is the positive peak, 180° is the falling center crossing, and 270° is the trough. One flash is scheduled each cycle after the selected phase plus the delay in milliseconds. A delay of zero schedules the HE rising edge at the phase crossing. The pulse width controls how long HE stays on.

Motion ramps in smoothly over one cycle or one second, whichever is longer. The strobe begins at the first selected phase after that ramp. Applying new strobe settings cancels any active or queued flash and schedules from the next selected phase crossing. Flash timing follows commanded motion. Motor slip, missed steps, and mechanical lag can shift the actual observed motion.

Stop disables the driver and HE immediately without returning to center. Disconnecting USB or missing the three-second keepalive also stops both outputs.

## Camera preview

Connect the USB capture card and click **Open camera preview**. Grant browser camera permission and select the capture card in the preview if multiple video inputs are listed. Once the device can be identified, the control panel opens the separate preview window when the card is detected, subject to browser popup settings. If the browser blocks the popup, use the button or allow popups for the local panel.

The preview uses video only, with no audio or recording. Every incoming frame is composited over the accumulated image. Black and near-black pixels are transparent, slightly brighter pixels are blended, and brighter areas replace the previous image in those locations. Raise **Black level** to make more of each incoming frame transparent. Use **Clear stack** to remove artifacts already accumulated in the image. Closing the preview releases the video input. **Light on** in either window pulses HE at 100 Hz with a 1 ms pulse width, even with the motor stopped. It overrides phase-triggered flashes until switched off.

## Jogging

Set the jog speed (default 10°/s) and hold **−** or **+**. With vibration stopped, the motor rotates by itself. With vibration running, the motor continues vibrating about a center that moves in the selected direction. Releasing the button stops the rotation of that center. The firmware ends a jog automatically if commands are interrupted.

## Frequency sweep

Enable **Frequency sweep**, then set the start frequency, end frequency, and duration. After the amplitude ramp at the start frequency, the controller moves toward the end frequency with updates at cycle boundaries. It holds the end frequency until you stop. Both upward and downward sweeps work. Very slow frequencies can delay the next frequency update until the current cycle completes. The panel displays the current commanded frequency while running.

The strobe follows the same phase timeline, including when a flash delay spans multiple cycles. Use a pulse width shorter than the shortest cycle in the sweep.

## USB serial protocol

Use USB CDC at 115200 with newline-terminated ASCII commands. Successful commands return `STATE` followed by a JSON object. Invalid commands return `ERR` followed by a description.

| Command | Description |
| --- | --- |
| `GET` | Read settings and run state. Also renews the keepalive. |
| `PING` | Renew the keepalive and read run state. Send at least once per second while running. |
| `START` | Verify driver communication and start the sweep. |
| `STOP` | Stop vibration and jogging and switch HE off. |
| `LIGHT 1` / `LIGHT 0` | Enable or disable 100 Hz, 1 ms light pulses. Keep sending `PING` while light mode is on. |
| `JOG 10` | Jog at a signed speed in degrees per second. Renew every 100 ms. Send `JOG 0` to end the jog. |
| `BOOTSEL` | Enter USB firmware upload mode while stopped. |
| `SET 1.8 20 90 0 0.2 1 300 10` | Sweep from 20 to 300 Hz over 10 seconds after ramp-up. |
| `SET 3.6 0.5 90 0 1 1` | Set amplitude in degrees, Hz, phase in degrees, delay in ms, pulse width in ms, and strobe enable (0 or 1). |

Amplitude is 0.1125–360°. Frequency starts at 0.05 Hz. There is no software step-rate ceiling. The achievable shaft motion depends on amplitude, frequency, motor torque, load, and how quickly the controller can emit pulses. At high rates verify the actual motion on the bench. Phase is 0–360°, with 360° equivalent to 0°. Delay is 0–5000 ms. Pulse width is 0.05–500 ms and must be shorter than one cycle when the strobe is enabled. Settings reset to defaults when the board reboots.

## Rebuild

Install the Earle Philhower Arduino-Pico core (built with 6.4.0) and run:

```powershell
arduino-cli compile --fqbn rp2040:rp2040:rpipico --output-dir build firmware/VibrationController
```

The resulting image is `build/VibrationController.ino.uf2`.

## Phase-stepped data collection

Install the Python dependencies with
python -m pip install pyserial opencv-python numpy scipy matplotlib.
The capture script uses the same USB command protocol as the control
panel. Disconnect the panel and close its camera preview before starting
a run so the script can open both devices. An example pilot run is:

    python collect_strobe.py data/pilot 5.13 50.17 150.13

The acquisition preview opens full-screen on the second monitor when
available, with the primary monitor as a fallback. Press Esc in the
preview to stop the run. Use --no-preview for unattended collection
or --preview X Y to open a window at specific screen coordinates. Captures, the stationary reference, and
the per-frame command metadata are recorded in the run directory.
The script waits ten seconds for the phone's HDMI feed. It uses a
0.9-degree peak command by default and limits test frequencies to
the demonstrated 160 Hz range.

Run the theoretical model with python frequency_response.py.
To overlay calibrated phase-stepped measurements, pass
--measurements measurements.csv after exporting the angle and position
columns listed in that script.

For the overhead camera geometry used in this rig, the tracker finds
the orange bolt heads and measures hub rotation from the blue shaft ring:

    python track_beam.py data/pilot
    python frequency_response.py --measurements data/pilot/measurements.csv

The tracker reports rejected frames. Inspect the captures and check the
optical hub angle before interpreting resonance or damping fits.

For profile identification independent of an optical hub-angle
measurement, fit the phase-stepped centerline and compare it to the
model after removing the same linear rotation term from both:

    python identify_shapes.py data/high-profile-1125 3 --band 124 160

The script writes a frequency-by-frequency shape summary and a
comparison plot and CSV for the strongest selected projection.
The capture CLI accepts an explicit drive up to 1.125 degrees.

For the marked shaft ring, request the capture card's 1440p stream and
prefer images that illuminate the blue stripe as well as the orange
tip markers:

    python collect_strobe.py data/marker-run 127.73 131.47 135.13 --resolution 2560 1440 --blue-marker
    python track_beam.py data/marker-run
    python plot_shaft_response.py figures/shaft-response.pdf data/marker-run

The tracker records individual optical angles in shaft-angles.csv
and the fitted shaft amplitude, phase, and residual in
shaft-response.csv. Its phase convention uses clockwise angle in the
camera image and a positive sine as the command reference.

To evaluate repeated visits without averaging them together, use
evaluate_repeats.py after track_beam.py. If the stationary image
overexposes the shaft center, track_beam.py accepts --shaft-center X Y
with calibrated coordinates from that run's reference image. The
repeat table uses the individual complex response from each visit.

    python track_beam.py data/final-mid --shaft-center 1157 761
    python evaluate_repeats.py data/final-mid
    python identify_shapes.py data/final-mid 2 --visit f001

Pass --repeat-summary to frequency_response.py to overlay complete
eight-phase rechecks while keeping the broader sweeps as the source
for local resonance fits. The capture options --phase-dwell and
--phase-retry lengthen the frame selection window without changing
the commanded motion or pulse width.

A continuous sweep makes an illustrative video. It uses slower
physical ramps near the observed mode bands and records the actual
controller frequency with each candidate camera image:

    python capture_sweep.py data/continuous-sweep
    python render_sweep.py data/continuous-sweep output/video/stroboscope-sweep.mp4 --seconds 120

The renderer validates the bolt and beam visibility, then selects the
nearest accepted frame for a uniformly advancing frequency label.
It also displays the source frame's recorded frequency and flash
setting. The video comes from the continuous sweep, while the
stepped captures remain the input to the quantitative FRF analysis.

The [continuous sweep MP4](media/stroboscope-sweep.mp4) is included
in the repository. To regenerate the paper's image-processing
illustrations from the corresponding tracked frame, run:

    python illustrate_tracking.py data/final-mid f001_p00.png figures --shaft-center 1157 761
