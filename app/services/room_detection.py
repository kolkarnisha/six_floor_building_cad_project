"""Room detection from a binary wall mask (connected components of free space)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import cv2
import numpy as np
from scipy import ndimage


@dataclass
class DetectedRoom:
    rect_px: Tuple[int, int, int, int]      # x0, y0, x1, y1 (pixels)
    area_px: int
    centroid_px: Tuple[float, float]
    name: str = "ROOM"


def detect_rooms(wall_mask: np.ndarray, min_area_frac: float = 0.004, gap_px: int = 0) -> List[DetectedRoom]:
    """Closes door gaps by dilating the walls, labels the remaining free space and drops the
    outside region (anything touching the image border) and tiny areas."""
    h, w = wall_mask.shape
    k = gap_px or max(3, int(0.03 * min(h, w)) | 1)
    closed = cv2.dilate(wall_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    free = closed == 0
    labels, n = ndimage.label(free)
    rooms: List[DetectedRoom] = []
    border = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])).tolist())
    for lab in range(1, n + 1):
        if lab in border:
            continue
        ys, xs = np.where(labels == lab)
        if len(xs) < min_area_frac * h * w:
            continue
        pad = k // 2
        rooms.append(DetectedRoom((int(xs.min() - pad), int(ys.min() - pad), int(xs.max() + pad), int(ys.max() + pad)),
                                  int(len(xs)), (float(xs.mean()), float(ys.mean()))))
    return rooms


def name_rooms(rooms: List[DetectedRoom], mm_per_px_x: float, mm_per_px_y: float) -> None:
    """Guess a room name from its area (m2) - a heuristic, the user can rename in CAD."""
    for r in rooms:
        w = (r.rect_px[2] - r.rect_px[0]) * mm_per_px_x
        h = (r.rect_px[3] - r.rect_px[1]) * mm_per_px_y
        a = w * h / 1e6
        if a >= 20:
            r.name = "LIVING"
        elif a >= 12:
            r.name = "BEDROOM"
        elif a >= 7:
            r.name = "KITCHEN"
        elif a >= 3:
            r.name = "TOILET"
        else:
            r.name = "STORE"
