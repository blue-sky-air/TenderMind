"""Bounding-box normalization helpers shared by local and remote parsers.

The public contract fixed by P1-00 uses top-left origin and coordinates
normalized to 0..1000. Raw parser coordinates are converted here and never
mixed into the shared contract.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from app.schemas.evidence import BBox


def _round(value: float) -> float:
    return round(float(value), 3)


def _valid_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def make_bbox(x0: float, y0: float, x1: float, y1: float) -> BBox | None:
    """Build a normalized BBox, returning None when it would be invalid."""

    values = [_round(value) for value in (x0, y0, x1, y1)]
    x0, y0, x1, y1 = values
    if x0 < 0 or y0 < 0 or x1 > 1000 or y1 > 1000:
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return BBox(x0=x0, y0=y0, x1=x1, y1=y1)


def bbox_from_points(
    raw_bbox: Sequence[Any] | None,
    *,
    page_width: Any,
    page_height: Any,
) -> BBox | None:
    """Convert top-left point coordinates into normalized 0..1000 coordinates."""

    if raw_bbox is None or len(raw_bbox) != 4:
        return None
    width = _valid_number(page_width)
    height = _valid_number(page_height)
    if width is None or height is None or width <= 0 or height <= 0:
        return None
    numbers = [_valid_number(value) for value in raw_bbox]
    if any(number is None for number in numbers):
        return None
    x0, y0, x1, y1 = (float(number) for number in numbers)  # type: ignore[arg-type]
    if x1 <= x0 or y1 <= y0:
        return None
    # Clip to the visible page before normalizing; reject boxes with no overlap.
    x0 = max(0.0, min(width, x0))
    x1 = max(0.0, min(width, x1))
    y0 = max(0.0, min(height, y0))
    y1 = max(0.0, min(height, y1))
    if x1 <= x0 or y1 <= y0:
        return None
    return make_bbox(
        x0 / width * 1000.0,
        y0 / height * 1000.0,
        x1 / width * 1000.0,
        y1 / height * 1000.0,
    )


def bbox_from_normalized_1000(raw_bbox: Sequence[Any] | None) -> BBox | None:
    """Validate coordinates that are already normalized to 0..1000."""

    if raw_bbox is None or len(raw_bbox) != 4:
        return None
    numbers = [_valid_number(value) for value in raw_bbox]
    if any(number is None for number in numbers):
        return None
    return make_bbox(*(float(number) for number in numbers))  # type: ignore[arg-type]


def bbox_from_mineru(
    raw_bbox: Sequence[Any] | None,
    *,
    page_width: Any = None,
    page_height: Any = None,
    unit: str | None = None,
) -> BBox | None:
    """Convert a MinerU bbox into the shared contract.

    MinerU's documented middle/content output uses top-left coordinates
    normalized to 0..1000. Some deployments/configurations expose raw page
    point coordinates; those are converted when ``unit='point'`` is declared or
    when any coordinate falls outside the 0..1000 range and page dimensions are
    available. Unreliable boxes return None so no fake coordinates are emitted.
    """

    if raw_bbox is None or len(raw_bbox) != 4:
        return None
    numbers = [_valid_number(value) for value in raw_bbox]
    if any(number is None for number in numbers):
        return None
    values = [float(number) for number in numbers]  # type: ignore[arg-type]
    unit_name = (unit or "").strip().lower()
    looks_like_points = unit_name in {"point", "points", "pt", "pixel", "px"}
    if not looks_like_points and any(value < 0 or value > 1000 for value in values):
        looks_like_points = True
    if looks_like_points:
        return bbox_from_points(
            values,
            page_width=page_width,
            page_height=page_height,
        )
    return bbox_from_normalized_1000(values)


def union_bboxes(boxes: Sequence[BBox]) -> BBox | None:
    """Union of valid normalized boxes; None when the list is empty/invalid."""

    if not boxes:
        return None
    return make_bbox(
        min(box.x0 for box in boxes),
        min(box.y0 for box in boxes),
        max(box.x1 for box in boxes),
        max(box.y1 for box in boxes),
    )
