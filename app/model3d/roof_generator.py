"""Roof slab, parapet with coping, stair / lift headroom, water tanks."""
from __future__ import annotations

from ..cad.staircase_generator import stair_steps  # noqa: F401  (re-exported for convenience)
from ..measurements import Layout
from ..variables import MATERIALS as M, BuildingParams
from .mesh_generator import MeshBuilder


def build_roof(mb: MeshBuilder, p: BuildingParams, typical: Layout) -> None:
    L, B = p.length, p.breadth
    zr = p.total_height                       # roof slab top
    st = p.slab_thickness
    o = p.outer_wall
    # slab: whole footprint except the stair well (the flight arrives at roof level)
    X0, Y0, X1, Y1 = typical.bounds
    ring = [(0, 0, L, X0), (0, B - X0, L, B), (0, X0, X0, B - X0), (L - X0, X0, L, B - X0)]
    for r in ring:
        mb.add_box(r[0], r[1], zr - st, r[2], r[3], zr, M["roof"], "roof")
    if typical.source == "detected":
        mb.add_box(0, 0, zr - st, L, B, zr, M["roof"], "roof")
    else:
        for r in typical.rooms:
            if r.type != "stair":
                mb.add_box(*r.rect[:2], zr - st, *r.rect[2:], zr, M["roof"], "roof")
    # parapet + coping
    ph = p.roof_height
    for (x0, y0, x1, y1) in ((0, 0, L, o), (0, B - o, L, B), (0, o, o, B - o), (L - o, o, L, B - o)):
        mb.add_box(x0, y0, zr, x1, y1, zr + ph, M["parapet"], "roof")
    mb.add_box(-40, -40, zr + ph, L + 40, o + 40, zr + ph + 60, M["coping"], "roof")
    mb.add_box(-40, B - o - 40, zr + ph, L + 40, B + 40, zr + ph + 60, M["coping"], "roof")
    mb.add_box(-40, o + 40, zr + ph, o + 40, B - o - 40, zr + ph + 60, M["coping"], "roof")
    mb.add_box(L - o - 40, o + 40, zr + ph, L + 40, B - o - 40, zr + ph + 60, M["coping"], "roof")

    # stair headroom (mumty) and lift overrun
    hh = p.headroom_height
    t = o
    for rc, col in ((typical.stair, M["wall_outer"]), (typical.lift, M["wall_accent"])):
        if not rc:
            continue
        x0, y0, x1, y1 = rc
        for wr in ((x0 - t / 2, y0 - t / 2, x1 + t / 2, y0 + t / 2), (x0 - t / 2, y1 - t / 2, x1 + t / 2, y1 + t / 2),
                   (x0 - t / 2, y0 + t / 2, x0 + t / 2, y1 - t / 2), (x1 - t / 2, y0 + t / 2, x1 + t / 2, y1 - t / 2)):
            mb.add_box(wr[0], wr[1], zr, wr[2], wr[3], zr + hh, col, "roof")
        mb.add_box(x0 - 150, y0 - 150, zr + hh, x1 + 150, y1 + 150, zr + hh + 150, M["coping"], "roof")
    # water tanks on the roof (north-west corner)
    for k in range(2):
        mb.add_cylinder(3000 + k * 2600, B - 3200, 1000, zr, zr + 1700, M["tank"], "roof")
