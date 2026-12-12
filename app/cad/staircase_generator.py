"""Dog-leg (two flight) staircase: plan primitives for DXF/PNG and step boxes for the 3D model."""
from __future__ import annotations

from typing import List, Tuple

from ..measurements import Prim, line, poly, rect, text

TREAD = 270.0
GAP = 200.0
LANDING = 1400.0


def _geometry(r, floor_h: float):
    x0, y0, x1, y1 = r
    W, D = x1 - x0, y1 - y0
    fw = (W - GAP) / 2
    run = D - LANDING
    n = max(4, int(run // 260))
    tread = run / n
    rise = (floor_h / 2) / n
    return x0, y0, x1, y1, fw, run, n, tread, rise


def stair_steps(r, floor_h: float) -> List[Tuple[float, float, float, float, float]]:
    """Solid step blocks (x0, y0, x1, y1, top_z) relative to the floor level.  Flight 1 goes
    up the left half, a landing at mid height, flight 2 comes back down the right half."""
    x0, y0, x1, y1, fw, run, n, tread, rise = _geometry(r, floor_h)
    steps = []
    for k in range(1, n + 1):                       # flight 1 (left, +y)
        steps.append((x0, y0 + (k - 1) * tread, x0 + fw, y0 + k * tread, k * rise))
    steps.append((x0, y0 + run, x1, y1, n * rise))  # landing
    half = floor_h / 2
    for k in range(1, n + 1):                       # flight 2 (right, -y)
        ya = y0 + run - (k - 1) * tread
        steps.append((x1 - fw, ya - tread, x1, ya, half + k * rise))
    return steps


def stair_prims(r, floor_h: float, up: bool = True) -> List[Prim]:
    x0, y0, x1, y1, fw, run, n, tread, rise = _geometry(r, floor_h)
    out: List[Prim] = [rect("STAIRS", x0, y0, x1, y1)]
    out.append(line("STAIRS", (x0 + fw, y0), (x0 + fw, y0 + run)))
    out.append(line("STAIRS", (x1 - fw, y0), (x1 - fw, y0 + run)))
    out.append(line("STAIRS", (x0, y0 + run), (x1, y0 + run)))
    for i in range(1, n):
        y = y0 + i * tread
        out.append(line("STAIRS", (x0, y), (x0 + fw, y)))
        out.append(line("STAIRS", (x1 - fw, y), (x1, y)))
    # direction arrows
    ax = x0 + fw / 2
    out.append(line("STAIRS", (ax, y0 + 250), (ax, y0 + run - 300)))
    out.append(poly("STAIRS", [(ax - 150, y0 + run - 650), (ax, y0 + run - 300), (ax + 150, y0 + run - 650)]))
    bx = x1 - fw / 2
    out.append(line("STAIRS", (bx, y0 + run - 300), (bx, y0 + 250)))
    out.append(poly("STAIRS", [(bx - 150, y0 + 600), (bx, y0 + 250), (bx + 150, y0 + 600)]))
    out.append(text("STAIRS", (ax, y0 + 600), "UP", 220))
    out.append(text("STAIRS", (bx, y0 + 600), "DN", 220))
    out.append(text("ROOM-TEXT", ((x0 + x1) / 2, y0 + run + LANDING / 2), "STAIRCASE", 230))
    out.append(text("ROOM-TEXT", ((x0 + x1) / 2, y0 + run + LANDING / 2 - 330),
                    f"{(x1 - x0) / 1000:.1f} x {(y1 - y0) / 1000:.1f} m", 170))
    return out
