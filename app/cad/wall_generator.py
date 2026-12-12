"""Walls, doors, windows, columns and beams as 2D primitives."""
from __future__ import annotations

from typing import List

from ..measurements import (Layout, Prim, door_prims, line, opening_rect, rect, text, wall_rect, window_prims)


def wall_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    for w in layout.pieces():
        x0, y0, x1, y1 = wall_rect(w)
        out.append(rect("WALL-OUTER" if w.exterior else "WALL-INNER", x0, y0, x1, y1, fill=True))
    return out


def opening_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    for o in layout.openings:
        t = layout.wall_thickness_for(o)
        if o.kind == "door":
            out += door_prims(o)
        elif o.kind in ("window", "balcony_door"):
            out += window_prims(o, t)
        elif o.kind == "opening":
            x0, y0, x1, y1 = opening_rect(o, t)
            if o.orient == "h":
                out += [line("DOORS", (x0, o.c), (x1, o.c))]
            else:
                out += [line("DOORS", (o.c, y0), (o.c, y1))]
    return out


def column_prims(layout: Layout) -> List[Prim]:
    s = layout.params.column_size / 2
    return [rect("COLUMNS", x - s, y - s, x + s, y + s, fill=True) for x, y in layout.columns]


def beam_prims(layout: Layout) -> List[Prim]:
    """Dashed beam lines on the structural grid between adjacent columns."""
    out: List[Prim] = []
    gx, gy = layout.grid_x, layout.grid_y
    s = layout.params.column_size / 2
    for y in gy:
        for a, b in zip(gx[:-1], gx[1:]):
            out.append(line("BEAMS", (a + s, y), (b - s, y)))
    for x in gx:
        for a, b in zip(gy[:-1], gy[1:]):
            out.append(line("BEAMS", (x, a + s), (x, b - s)))
    return out


def schedule_tags(layout: Layout) -> List[Prim]:
    """Door / window marks placed just outside the opening."""
    out: List[Prim] = []
    for o in layout.openings:
        if not o.mark or o.kind == "opening":
            continue
        d = layout.wall_thickness_for(o) / 2 + 260
        sgn = {"S": -1, "N": 1, "W": -1, "E": 1}[o.face] if o.face else (-o.swing)
        pos = (o.mid, o.c + sgn * d) if o.orient == "h" else (o.c + sgn * d, o.mid)
        out.append(text("ANNOTATION", pos, o.mark, 140))
    return out
