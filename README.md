# Phase-locked stroboscope for vibration experiments

This stroboscope lets you see a vibrating object at a repeatable point in its cycle with an ordinary camera. A BIGTREETECH SKR Pico drives a NEMA 17 stepper through its onboard TMC2209 and pulses the illumination at a selected phase of the motion command. A local browser panel controls the motor and light and displays a live camera preview.

Built by John Felt at Virginia Tech. The demonstration uses a center-driven PLA beam with weighted tips. The three rows below pair predicted and measured bending profiles with overhead strobe images.

![Three beam modes with measured and predicted profiles beside a phase-locked camera image](media/final-mode-comparison.png)

[Watch the measured 2.15–160 Hz sweep (MP4)](media/stroboscope-sweep.mp4). The playback advances at a constant frequency rate using selected, illuminated camera frames. For quantitative gain and phase, use the phase-stepped measurements below.

## Build the rig

| Part | How it is used |
| --- | --- |
| BIGTREETECH SKR Pico and a 1.8° bipolar stepper | Connect the motor to X. The board generates the step and light timing. |
| DC supply and current-limited LED lighting | Connect the supply to the board power input and a compatible, current-limited LED circuit to HE. HE switches the board supply. The demonstration used three LEDs in series from a 12 V supply. |
| Foam-board enclosure and rigid motor mount | Keep ambient light out and mount the motor and specimen inside. Leave room for motion on either side, secure any added weights, and keep the controller and supply outside. |
| Fixed overhead camera | Point the camera through the lid. The demonstration used a phone with HDMI output and a USB capture card. A browser-visible USB camera can also be selected for live preview. |
| Optional markers for beam tracking | Paint both tip targets orange. Secure a rigid ring to the shaft and place a narrow blue radial stripe near its rim. The demonstration used a 75 mm ring. |

Keep the enclosure closed during flashing, and turn off the motor supply before rewiring. Check the motor's current rating against the firmware setting before enabling motion. Keep hands clear of the moving specimen and use a separate rigid guard if the specimen or weights could come loose.

![Inside the foam-board stroboscope enclosure](media/enclosure-interior.jpg)

## Run the stroboscope

1. Flash [VibrationController.uf2](firmware/VibrationController.uf2) using the SKR Pico's USB bootloader. With the motor supply off, use the board's BOOT jumper and reset according to the [SKR Pico documentation](https://github.com/bigtreetech/docs/blob/master/docs/SKR%20Pico.md). Copy the UF2 to the boot drive, remove the jumper, and reset to run the firmware.
2. From the repository root, run the command below. Open [http://localhost:8765](http://localhost:8765) in desktop Chrome or Edge, select **Connect USB**, and choose the controller.
3. Open **Camera preview**, allow camera access, and select your camera or capture card. Use **Light on** to frame and focus the specimen, then switch it off before testing.
4. Check the specimen clearance, enable motor power, and start at a low frequency and small peak angle. The default command is **0.9° peak at 0.5 Hz**. Use **Stop** when finished. The controller treats the current position as center on each start.

```sh
python -m http.server 8765 --bind 127.0.0.1 --directory web
```

The controller schedules a flash once per motion cycle at the selected phase plus a tunable delay. **90°** is the positive peak of the commanded sine. Change the phase or delay to see different points in the cycle. At high frequencies, shorten the flash width to limit blur. The live preview can retain illuminated pixels across camera frames, which helps when the camera shutter misses some flashes. Use **Clear stack** after changing the timing.

The firmware runs open-loop. Check actual shaft motion before interpreting a high-frequency test. The downloadable firmware uses a lower X-driver current than the experimental build. The measured sweep reflects the original setup, drive current, and beam. See the [controller reference](docs/controller.md) for firmware rebuilding, timing, the USB protocol, and current settings.

## Collect and analyze measurements

The collection scripts use Windows DirectShow. The offline analysis runs with Python and the packages in [requirements.txt](requirements.txt). The example below runs on Python 3.12 and needs no motor, camera, or browser.

```sh
python -m pip install -r requirements.txt
python frequency_response.py --measurements examples/beam-sweep.csv --intermediate-measurements examples/beam-intermediate.csv --fit-band 2.55 2.90 --fit-band 44 50.2 --output output/beam-response.pdf
```

The example uses real beam measurements. The main CSV contains phases from the original sweeps. The intermediate CSV adds 12 measured frequencies to the display. The plot shows flexural gain and phase relative to the shaft at the tip and at 75% of the span. The beam model uses the demonstration specimen's dimensions and mass. To analyze another specimen, update the model inputs in `frequency_response.py` and use its half-span for optical scaling.

![Tracking overlay showing the shaft stripe, orange tip markers, and sampled beam centerline](media/image-tracking-detail.png)

See the [acquisition guide](docs/acquisition.md) for new captures, quality checks, repeat visits, and sweep video rendering.
