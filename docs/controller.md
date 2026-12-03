# Controller reference

## Timing

Commanded displacement follows amplitude times sine of phase. Amplitude is center-to-peak in motor-shaft degrees. The firmware assumes a 1.8Â° motor and rounds to the nearest 0.1125Â° microstep. Phase 0Â° is the rising center crossing, 90Â° is the positive peak, 180Â° is the falling center crossing, and 270Â° is the trough. One flash is scheduled each cycle after the selected phase plus the delay in milliseconds. A delay of zero schedules the HE rising edge at the phase crossing. The pulse width controls how long HE stays on.

Motion ramps in smoothly over one cycle or one second, whichever is longer. The strobe begins at the first selected phase after that ramp. Applying new strobe settings cancels any active or queued flash and schedules from the next selected phase crossing. Flash timing follows commanded motion. Motor slip, missed steps, and mechanical lag can shift the actual observed motion.

Stop disables the driver and HE immediately without returning to center. Disconnecting USB or missing the three-second keepalive also stops both outputs.

## Camera preview

Connect the USB capture card and click **Open camera preview**. Grant browser camera permission and select the capture card in the preview if multiple video inputs are listed. Once the device can be identified, the control panel opens the separate preview window when the card is detected, subject to browser popup settings. If the browser blocks the popup, use the button or allow popups for the local panel.

The preview uses video only, with no audio or recording. Every incoming frame is composited over the accumulated image. Black and near-black pixels are transparent, slightly brighter pixels are blended, and brighter areas replace the previous image in those locations. Raise **Black level** to make more of each incoming frame transparent. Use **Clear stack** to remove artifacts already accumulated in the image. Closing the preview releases the video input. **Light on** in either window pulses HE at 100 Hz with a 1 ms pulse width, even with the motor stopped. It overrides phase-triggered flashes until switched off.

## Jogging

Set the jog speed (default 10Â°/s) and hold **âˆ’** or **+**. With vibration stopped, the motor rotates by itself. With vibration running, the motor continues vibrating about a center that moves in the selected direction. Releasing the button stops the rotation of that center. The firmware ends a jog automatically if commands are interrupted.

## Frequency sweep

Enable **Frequency sweep**, then set the start frequency, end frequency, and duration. After the amplitude ramp at the start frequency, the controller moves toward the end frequency with updates at cycle boundaries. It holds the end frequency until you stop. Both upward and downward sweeps work. Very slow frequencies can delay the next frequency update until the current cycle completes. The panel displays the current commanded frequency while running.

The strobe follows the same phase timeline, including when a flash delay spans multiple cycles. Use a pulse width shorter than the shortest cycle in the sweep.

## USB serial protocol

Use USB CDC at 115200 with newline-terminated ASCII commands. Successful commands return `STATE` followed by a JSON object. Invalid commands return `ERR` followed by a description.

| Command | Description |
| --- | --- |
| `GET` | Read settings and run state. Also renews the keepalive. |
| `PING` | Renew the keepalive and read run state. Send at least once per second while running. |
| `START` | Verify driver communication and start fixed-frequency motion or a configured sweep. |
| `STOP` | Stop vibration and jogging and switch HE off. |
| `LIGHT 1` / `LIGHT 0` | Enable or disable 100 Hz, 1 ms light pulses. Keep sending `PING` while light mode is on. |
| `JOG 10` | Jog at a signed speed in degrees per second. Renew every 100 ms. Send `JOG 0` to end the jog. |
| `BOOTSEL` | Enter USB firmware upload mode while stopped. |
| `SET 0.9 20 90 0 0.2 1 80 10` | Sweep from 20 to 80 Hz over 10 seconds after ramp-up. |
| `SET 0.9 0.5 90 0 1 1` | Set amplitude in degrees, Hz, phase in degrees, delay in ms, pulse width in ms, and strobe enable (0 or 1). |

Amplitude is 0.1125â€“360Â°. Frequency starts at 0.05 Hz. There is no software step-rate ceiling. The achievable shaft motion depends on amplitude, frequency, motor torque, load, and how quickly the controller can emit pulses. At high rates verify the actual motion on the bench. Phase is 0â€“360Â°, with 360Â° equivalent to 0Â°. Delay is 0â€“5000 ms. Pulse width is 0.05â€“500 ms and must be shorter than one cycle when the strobe is enabled. Settings reset to defaults when the board reboots.

## Rebuild the firmware

Install the Earle Philhower Arduino-Pico core (built with 6.4.0) and run:

```powershell
arduino-cli compile --fqbn rp2040:rp2040:rpipico --output-dir build firmware/VibrationController
```

Set `DriverRunCurrent` in the sketch to suit the motor and cooling before compiling. The bundled firmware uses IRUN 15, approximately 0.89 A RMS per phase with 0.11-ohm sense resistors. IHOLD is 4. The laboratory experiment used IRUN 31, approximately 1.77 A RMS, above the board's continuous-duty guideline. The recorded sweep performance therefore does not establish a verified frequency limit for the bundled image.

The resulting image is `build/VibrationController.ino.uf2`.
