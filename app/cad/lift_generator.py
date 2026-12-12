"""Lift shaft: plan primitives and 3D geometry."""
from __future__ import annotations

from typing import List

from ..measurements import Prim, line, rect, text


def lift_prims(r) -> List[Prim]:
    x0, y0, x1, y1 = r
    out: List[Prim] = [rect("LIFT", x0, y0, x1, y1, fill=False)]
    ix0, iy0, ix1, iy1 = x0 + 200, y0 + 250, x1 - 200, y1 - 200      # lift car
    out.append(rect("LIFT", ix0, iy0, ix1, iy1))
    out.append(line("LIFT", (ix0, iy0), (ix1, iy1)))
    out.append(line("LIFT", (ix0, iy1), (ix1, iy0)))
    out.append(text("ROOM-TEXT", ((x0 + x1) / 2, (y0 + y1) / 2 + 80), "LIFT", 230))
    out.append(text("ROOM-TEXT", ((x0 + x1) / 2, (y0 + y1) / 2 - 260), f"{(x1 - x0) / 1000:.1f} x {(y1 - y0) / 1000:.1f}", 160))
    return out


def lift_car_box(r):
    """Lift car volume (x0, y0, x1, y1, height) for the 3D model."""
    x0, y0, x1, y1 = r
    return (x0 + 250, y0 + 300, x1 - 250, y1 - 250, 2300.0)
