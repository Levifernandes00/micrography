from __future__ import annotations

from dataclasses import dataclass
from math import pi

import cv2
import numpy as np


@dataclass(frozen=True)
class RegionMetrics:
    label: int
    contour_area_px: float
    perimeter_px: float
    circularity: float
    is_rounded: bool


@dataclass(frozen=True)
class ImageReport:
    image_path: str
    image_width_px: int
    image_height_px: int
    black_balls_count: int
    rounded_balls_count: int
    pct_rounded_balls: float
    pct_black_balls_contour_area: float


def _compute_circularity(area_px: float, perimeter_px: float) -> float:
    # Circularity is 1.0 for perfect circles and approaches 0 for elongated shapes.
    if perimeter_px <= 0:
        return 0.0
    return float(4.0 * pi * area_px / (perimeter_px * perimeter_px))


def _largest_contour(contours: list[np.ndarray]) -> np.ndarray | None:
    if not contours:
        return None
    # Pick the contour with the largest area; it tends to be the "main body" of the region.
    return max(contours, key=cv2.contourArea)


def _mask_cleanup(mask: np.ndarray) -> np.ndarray:
    # `mask` is expected to be uint8 with values 0 or 255.
    kernel = np.ones((3, 3), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    return mask


def _build_black_ball_mask(gray: np.ndarray) -> np.ndarray:
    """
    Build a binary mask for dark balls.

    Heuristic:
    - invert grayscale so balls become bright
    - Otsu threshold to segment them
    - cleanup with morphology
    """
    # Invert so dark objects become bright for thresholding.
    inv = cv2.bitwise_not(gray)

    # Otsu gives a reasonably robust cutoff across many microscopes/backgrounds.
    _, th = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = _mask_cleanup(th)
    return th


def _extract_contour_metrics_from_mask(
    region_mask_u8: np.ndarray,
    label: int,
    *,
    min_area_px: float,
    circularity_threshold: float,
) -> tuple[RegionMetrics, np.ndarray] | None:
    # Contours operate on binary masks. Ensure correct type.
    region_mask_u8 = (region_mask_u8 > 0).astype(np.uint8) * 255

    contours_info = cv2.findContours(region_mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = contours_info[0] if len(contours_info) == 2 else contours_info[1]
    contour = _largest_contour(contours)
    if contour is None:
        return None

    area_px = float(cv2.contourArea(contour))
    if area_px < float(min_area_px):
        return None

    perimeter_px = float(cv2.arcLength(contour, True))
    circularity = _compute_circularity(area_px=area_px, perimeter_px=perimeter_px)
    is_rounded = circularity > float(circularity_threshold)

    # “Filled” area: contour area enclosed by each ball boundary.
    return RegionMetrics(
        label=label,
        contour_area_px=area_px,
        perimeter_px=perimeter_px,
        circularity=circularity,
        is_rounded=is_rounded,
    ), contour


def _segment_regions_watershed(
    mask_u8: np.ndarray,
    gray: np.ndarray,
    *,
    min_marker_dist_ratio: float = 0.4,
) -> list[tuple[int, np.ndarray]]:
    """
    Split touching balls using watershed.

    Returns:
      list of (label, region_mask_u8) pairs for labels > 1.
    """
    kernel = np.ones((3, 3), dtype=np.uint8)

    # Distance transform highlights ball centers for separating touching instances.
    dist = cv2.distanceTransform(mask_u8, cv2.DIST_L2, 5)
    if dist.max() <= 0:
        return []

    dist_norm = dist / float(dist.max())

    sure_fg = (dist_norm > float(min_marker_dist_ratio)).astype(np.uint8) * 255
    sure_bg = cv2.dilate(mask_u8, kernel, iterations=3)
    unknown = cv2.subtract(sure_bg, sure_fg)

    # connectedComponents expects 8-bit single-channel.
    num_markers, markers = cv2.connectedComponents(sure_fg)
    # markers: 0 background; markers>=1 foreground components.
    markers = markers + 1
    markers[unknown == 255] = 0

    # watershed needs a 3-channel image.
    img_3 = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    markers_ws = cv2.watershed(img_3, markers)

    labels = [int(l) for l in np.unique(markers_ws) if l > 1]
    regions: list[tuple[int, np.ndarray]] = []
    for label in labels:
        region_mask = (markers_ws == label).astype(np.uint8) * 255
        regions.append((label, region_mask))
    return regions


def _segment_regions_contours(
    mask_u8: np.ndarray,
) -> list[tuple[int, np.ndarray]]:
    """
    Fallback segmentation: each external contour becomes a region mask.
    This will merge touching balls (by design).
    """
    contours_info = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = contours_info[0] if len(contours_info) == 2 else contours_info[1]
    regions: list[tuple[int, np.ndarray]] = []
    for i, contour in enumerate(contours, start=1):
        region_mask = np.zeros(mask_u8.shape[:2], dtype=np.uint8)
        cv2.drawContours(region_mask, [contour], -1, color=255, thickness=-1)
        regions.append((i, region_mask))
    return regions


def analyze_image(
    image_path: str,
    *,
    min_area_px: float = 40.0,
    circularity_threshold: float = 0.75,
    watershed: bool = False,
) -> ImageReport:
    gray = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError(f"Could not read image: {image_path}")

    image_h, image_w = gray.shape[:2]
    mask = _build_black_ball_mask(gray)

    if watershed:
        regions = _segment_regions_watershed(mask, gray)
    else:
        regions = _segment_regions_contours(mask)

    region_metrics: list[RegionMetrics] = []
    for label, region_mask in regions:
        metrics_and_contour = _extract_contour_metrics_from_mask(
            region_mask,
            label,
            min_area_px=min_area_px,
            circularity_threshold=circularity_threshold,
        )
        if metrics_and_contour is not None:
            metrics, _contour = metrics_and_contour
            region_metrics.append(metrics)

    black_count = len(region_metrics)
    rounded_count = sum(1 for r in region_metrics if r.is_rounded)
    pct_rounded = 0.0 if black_count == 0 else (100.0 * rounded_count / black_count)

    image_area_px = float(image_w * image_h)
    contour_area_sum = float(sum(r.contour_area_px for r in region_metrics))
    pct_contour_area = 0.0 if image_area_px <= 0 else (100.0 * contour_area_sum / image_area_px)

    return ImageReport(
        image_path=image_path,
        image_width_px=image_w,
        image_height_px=image_h,
        black_balls_count=black_count,
        rounded_balls_count=rounded_count,
        pct_rounded_balls=pct_rounded,
        pct_black_balls_contour_area=pct_contour_area,
    )


def build_debug_overlay(
    image_path: str,
    *,
    min_area_px: float = 40.0,
    circularity_threshold: float = 0.75,
    watershed: bool = False,
) -> np.ndarray:
    """
    Build an annotated BGR image with accepted ball contours and short metrics.

    Colors:
    - Green: rounded balls (circularity > threshold)
    - Red: non-rounded balls
    """
    gray = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError(f"Could not read image: {image_path}")

    overlay = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    mask = _build_black_ball_mask(gray)
    regions = _segment_regions_watershed(mask, gray) if watershed else _segment_regions_contours(mask)

    for label, region_mask in regions:
        metrics_and_contour = _extract_contour_metrics_from_mask(
            region_mask,
            label,
            min_area_px=min_area_px,
            circularity_threshold=circularity_threshold,
        )
        if metrics_and_contour is None:
            continue

        metrics, contour = metrics_and_contour
        # OpenCV uses BGR; this is bright green or bright red.
        color = (0, 255, 0) if metrics.is_rounded else (0, 0, 255)
        cv2.drawContours(overlay, [contour], -1, color=color, thickness=2)

        m = cv2.moments(contour)
        if m["m00"] != 0:
            cx = int(m["m10"] / m["m00"])
            cy = int(m["m01"] / m["m00"])
            tag = f"{label}:{metrics.circularity:.2f}"
            cv2.putText(overlay, tag, (cx, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1, cv2.LINE_AA)

    return overlay

