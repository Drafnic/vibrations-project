# Capture and analyze a beam

## Phase-stepped capture on Windows

Install the packages with `python -m pip install -r requirements.txt`. Close the browser camera preview and disconnect the panel from USB before running the script. Check the port in Device Manager or with `python -m serial.tools.list_ports`. Set `--camera` to the index of your capture device, starting with 0.

Use a dark enclosure, a stationary overhead camera, orange targets at the tips, and a rigid shaft ring with a blue radial mark. Keep the entire beam in frame. The following example uses a low drive to check the capture and tracking before sweeping. Replace `COM10` with your port.

```powershell
python collect_strobe.py data/pilot 2.5 3.0 4.0 --port COM10 --camera 0 --amplitude 0.225 --width 0.5 --resolution 1920 1080 --blue-marker
python track_beam.py data/pilot --half-length 0.15
python frequency_response.py --measurements data/pilot/measurements.csv --output output/pilot-response.pdf
```

Use a fresh run directory for each acquisition. The script gives the camera ten seconds to start and saves a stationary reference, selected frames, and per-frame timing metadata. It captures eight phases by default. The preview opens on the second monitor when available. Press Esc in the preview to stop the run. Use `--no-preview` to disable it or `--preview X Y` to position a window.

`--half-length` is the distance from the shaft center to the tip marker in meters. Verify the tracker found both tip markers and the shaft stripe. If the automatically detected shaft center is wrong, use `--shaft-center X Y` with pixel coordinates from the same run's reference frame. Review `diagnostics.csv`, `shaft-angles.csv`, and `shaft-response.csv` for missing phases, unusually large harmonic-fit residuals, and weak or inconsistent shaft motion. Increase `--phase-dwell` or `--phase-retry` if the preview is clear but too many individual frames miss the flash.

For a different specimen, adjust the model parameters and check the station mapping before comparing results. Use closely spaced points on both sides of a peak for a local resonance fit and repeat measurements at selected frequencies to check repeatability.

```powershell
python plot_shaft_response.py output/shaft-response.pdf data/pilot
python evaluate_repeats.py data/pilot
python identify_shapes.py data/pilot 1 --band 2.5 4.0
```

Repeat analysis requires multiple visits to a frequency. Pass the resulting file with `--repeat-summary` to overlay eight-phase repeat visits. Use `--fit-band LOW HIGH` to request a local complex fit to the main measurements. Each fit band needs at least seven measured frequencies. Intermediate measurements passed with `--intermediate-measurements` supplement the plot.

## Continuous sweep video

`capture_sweep.py` uses the demonstration specimen's 2.15–160 Hz sequence. Review the `PLAN` at the top of the script before running on your hardware. Each row sets start and end Hz, duration in seconds, peak shaft angle in degrees, and flash phase in degrees. This recorder and its quality filter are designed for an upward sweep and visible orange tip markers. For an arbitrary manual sweep, use the browser panel's frequency sweep controls.

```powershell
python capture_sweep.py data/continuous-sweep --port COM10 --camera 0
python render_sweep.py data/continuous-sweep output/video/stroboscope-sweep.mp4 --seconds 120
```

Rendering requires FFmpeg on PATH. It screens for visible bolt markers and beam centerlines and selects frames for a uniformly advancing frequency label. Each displayed frame also shows its recorded drive frequency. Use phase-stepped captures for the quantitative frequency response.

## Reproduce the upper-band repeatability figure

The included upper-band and fine-step visit summaries contain the
fitted shaft and beam motion from each eight-phase visit. The plot
script preserves ascending, descending, and extra revisits as
separate markers and prints the local fit for each pass.

```powershell
python plot_upper_repeats.py examples/upper-band-visits.csv output/upper-response-repeats.pdf --fine examples/upper-fine-visits.csv
```
