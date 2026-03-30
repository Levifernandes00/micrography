# Micrography Ball Counter

Counts dark "black balls" in micrograph images and reports:
- number of black balls
- percent of rounded balls (by count)
- percent contour area of black balls vs full image area

## Metric definitions

- Circularity formula: `circularity = 4 * pi * area / perimeter^2`
- Rounded rule: `rounded = circularity > circularity_threshold`
  - the comparison is strict (`>`), not `>=`
- `pct_rounded_balls = 100 * rounded_balls_count / black_balls_count`
- `pct_black_balls_contour_area = 100 * sum(contour_area_px) / (image_width * image_height)`

## Setup

```sh
cd "/Users/levi/Documents/Projects/CelerPro/arca/integrations/micrography"
python3.12 -m venv .venv
.venv/bin/pip install --no-cache-dir -r requirements.txt
```

## Run (explicit images)

```sh
cd "/Users/levi/Documents/Projects/CelerPro/arca/integrations/micrography"
.venv/bin/python -m micrography \
  "data/260072/26M0002/26M0002 (100x) 1.jpg" \
  "data/260074/26M0003/26M0003 (100x) 2.jpg" \
  "data/260074/26M0003/26M0003 (100x) 3.jpg"
```

Options:
- `--min-area N` : ignore tiny regions (pixels)
- `--circularity-threshold X` : rounded if circularity > X (default 0.75)
- `--no-watershed` : do not split touching balls
- `--debug-overlay-dir PATH` : write annotated overlays for visual QA

## Run (scan data folder)

This scans recursively under `data/` (or `--data-dir`) and only processes images
whose filename contains `(100x)` (case-insensitive).

```sh
cd "/Users/levi/Documents/Projects/CelerPro/arca/integrations/micrography"
.venv/bin/python -m micrography --scan --data-dir data
```

## Review UI (Yes/No + corrections)

Launch desktop reviewer with contour overlays and the prompt "Is it right?".

```sh
cd "/Users/levi/Documents/Projects/CelerPro/arca/integrations/micrography"
.venv/bin/python -m micrography --scan --data-dir data --review-ui
```

Optional CSV path:

```sh
.venv/bin/python -m micrography --scan --data-dir data --review-ui --review-csv review_results.csv
```

UI behavior:
- shows one image at a time with drawn contours and labels
- shows two large main indicators for evaluation:
  - `Density` = `rounded_balls_count`
  - `Nodularity` = `pct_rounded_balls`
- supports parameter changes (`min_area`, `circularity_threshold`, `watershed`) + rerun
  - parameter panel is hidden by default; click `Show Parameters` to unhide
  - `Rerun with parameters` recomputes analysis for the current image and redraws contours
- asks `Is it right?` with `Yes` / `No`
- `No` flow:
  - first `No` click hides `Yes/No`
  - shows correction panel + `Confirm` and `Cancel`
  - fill `corrected_density` and `corrected_nodularity (%)`
  - click `Confirm` to save and move next
  - click `Cancel` to discard No state and return to `Yes/No`
- `Yes` saves immediately without correction fields
- reviewer theme follows CelerPro style cues (dark panels + orange primary actions)

Troubleshooting:
- If `--review-ui` fails with `ModuleNotFoundError: No module named '_tkinter'`, your Python build has no Tk support.
- Install a Tk-enabled Python distribution, recreate `.venv`, reinstall requirements, then retry.

CSV columns in `review_results.csv`:
- timestamp, image_path, decision
- computed density and nodularity
- parameters used for that decision
- corrected density and corrected nodularity

## Debug overlay example

```sh
cd "/Users/levi/Documents/Projects/CelerPro/arca/integrations/micrography"
.venv/bin/python -m micrography --scan --data-dir data --debug-overlay-dir debug_overlays
```

Overlay colors:
- green contour: rounded ball
- red contour: non-rounded ball
- label format: `<region_id>:<circularity>`

## Assumptions and tuning tips

- Segmentation uses grayscale inversion + Otsu threshold + morphology.
- Default mode does not use watershed (`--no-watershed` behavior by default).
- If too many tiny dots are counted, increase `--min-area`.
- If rounded classification feels too strict/loose, tune `--circularity-threshold`.
- Cases with strong illumination gradients, scratches, or very low contrast may need parameter tuning.

