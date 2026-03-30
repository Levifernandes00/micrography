from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from typing import Iterable

import cv2

from micrography.ball_counter import analyze_image, build_debug_overlay

MAGNIFICATION_PATTERN = re.compile(r"\(100x\)", flags=re.IGNORECASE)


def _iter_images_under(data_dir: Path) -> Iterable[Path]:
    # Only process filenames containing (100x) in a case-insensitive way.
    exts = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")

    for root, _dirs, files in os.walk(data_dir):
        for name in files:
            if not name.lower().endswith(exts):
                continue
            if not MAGNIFICATION_PATTERN.search(name):
                continue
            yield Path(root) / name


def _print_report(r) -> None:
    print(r.image_path)
    print(f"  black_balls_count: {r.black_balls_count}")
    print(f"  rounded_balls_count: {r.rounded_balls_count}")
    print(f"  pct_rounded_balls: {r.pct_rounded_balls:.2f}%")
    print(f"  pct_black_balls_contour_area: {r.pct_black_balls_contour_area:.2f}%")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="micrography", description="Count dark balls in micrograph images.")
    p.add_argument("images", nargs="*", help="Image paths to analyze (optional if --data-dir is used).")
    p.add_argument(
        "--data-dir",
        default=str(Path("data")),
        help="If set, scan this directory recursively for (100x) images.",
    )
    p.add_argument("--scan", action="store_true", help="Scan --data-dir instead of using positional images.")
    p.add_argument("--min-area", type=float, default=40.0, help="Minimum region area in pixels to count as a ball.")
    p.add_argument(
        "--circularity-threshold",
        type=float,
        default=0.75,
        help="Rounded if circularity is strictly greater than this value.",
    )
    p.add_argument("--no-watershed", action="store_true", help="Do not split touching balls (simpler segmentation).")
    p.add_argument(
        "--debug-overlay-dir",
        type=str,
        default=None,
        help="Optional output directory for annotated debug images (contours + circularity labels).",
    )
    p.add_argument("--review-ui", action="store_true", help="Launch desktop review UI over selected images.")
    p.add_argument(
        "--review-csv",
        type=str,
        default="review_results.csv",
        help="CSV file path used by --review-ui.",
    )

    args = p.parse_args(argv)

    watershed = not args.no_watershed

    image_paths: list[str]
    if args.scan:
        data_dir = Path(args.data_dir)
        if not data_dir.exists():
            p.error(f"--data-dir does not exist: {data_dir}")
        image_paths = [str(path) for path in sorted(_iter_images_under(data_dir))]
        if not image_paths:
            print(f"No (100x) images found under: {data_dir}")
            return 1
    else:
        if not args.images:
            p.error("Provide image paths or use --scan with --data-dir.")
        image_paths = list(args.images)

    if args.review_ui:
        try:
            from micrography.review_ui import run_review_ui
        except ModuleNotFoundError as exc:
            if exc.name == "_tkinter":
                p.error(
                    "Tkinter is not available in this Python build (_tkinter missing). "
                    "Install a Tk-enabled Python (e.g. python.org installer) or install tkinter for your system, "
                    "then recreate .venv and retry --review-ui."
                )
            raise
        run_review_ui(image_paths=image_paths, csv_path=Path(args.review_csv))
        return 0

    for img in image_paths:
        rep = analyze_image(
            img,
            min_area_px=args.min_area,
            circularity_threshold=args.circularity_threshold,
            watershed=watershed,
        )
        _print_report(rep)

        if args.debug_overlay_dir:
            out_dir = Path(args.debug_overlay_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            overlay = build_debug_overlay(
                img,
                min_area_px=args.min_area,
                circularity_threshold=args.circularity_threshold,
                watershed=watershed,
            )
            out_name = f"{Path(img).stem}_overlay.png"
            out_path = out_dir / out_name
            cv2.imwrite(str(out_path), overlay)
            print(f"  debug_overlay: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

