"""Assembles the full 3D building: walls with openings, slabs, columns, stairs, lift, balconies,
roof, facade, ground, parking, compound wall and landscaping."""
from __future__ import annotations

from typing import Callable, Optional

from ..cad.lift_generator import lift_car_box
from ..cad.staircase_generator import stair_steps
from ..measurements import Layout, Opening, build_layout, opening_rect, site_layout
from ..variables import MATERIALS as M, BuildingParams
from .extrusion import extrude_rect, extrude_wall
from .mesh_generator import MeshBuilder
from .roof_generator import build_roof


class Building3D:
    def __init__(self, params: BuildingParams, ground: Optional[Layout] = None, typical: Optional[Layout] = None):
        self.p = params
        self.ground = ground or build_layout(params, "ground")
        self.typical = typical or build_layout(params, "typical")
        self.mb = MeshBuilder()

    # ------------------------------------------------------------------------------
    def build(self, progress: Optional[Callable[[int, str], None]] = None) -> MeshBuilder:
        say = progress or (lambda pct, msg: None)
        p = self.p
        say(5, "Ground surface, parking and landscaping")
        self._site()
        for i in range(p.floors):
            say(10 + int(60 * i / p.floors), f"Floor {i}: walls, openings, slab, columns, stairs")
            self._floor(i)
        say(75, "Slabs and balconies")
        self._slabs_and_balconies()
        say(88, "Roof, parapet, headroom and tanks")
        build_roof(self.mb, p, self.typical)
        say(95, "Lift shaft")
        self._lift()
        return self.mb

    # ------------------------------------------------------------------------------
    def _floor(self, i: int) -> None:
        p, mb = self.p, self.mb
        lay = self.ground if i == 0 else self.typical
        z0 = i * p.floor_height
        z1 = (i + 1) * p.floor_height - p.slab_thickness
        for w in lay.pieces():
            col = M["wall_outer"] if w.exterior else M["wall_inner"]
            extrude_wall(mb, w, z0, z1, col, "walls")
        for o in lay.openings:
            self._opening(lay, o, z0, z1)
        s = p.column_size / 2
        for (x, y) in lay.columns:
            mb.add_box(x - s, y - s, z0, x + s, y + s, z1, M["column"], "columns")
        # facade accent band on the stair / lift core (north face)
        if i > 0 and lay.stair and lay.lift:
            x0, x1 = lay.stair[0], lay.lift[2]
            mb.add_box(x0, p.breadth - 40, z0 + 300, x1, p.breadth + 40, z1 - 300, M["wall_accent"], "walls")
        # stairs
        if lay.stair:
            for (a, b, c, d, top) in stair_steps(lay.stair, p.floor_height):
                mb.add_box(a, b, z0, c, d, z0 + top, M["stair"], "stairs")

    def _opening(self, lay: Layout, o: Opening, z0: float, z1: float) -> None:
        mb = self.mb
        t = lay.wall_thickness_for(o)
        rc = opening_rect(o, t)
        # sill below and lintel above the gap
        if o.sill > 0:
            mb.add_box(rc[0], rc[1], z0, rc[2], rc[3], z0 + o.sill, M["wall_outer"] if o.face else M["wall_inner"], "walls")
        if o.head < z1 - z0:
            mb.add_box(rc[0], rc[1], z0 + o.head, rc[2], rc[3], z1, M["wall_outer"] if o.face else M["wall_inner"], "walls")
        g = 40.0
        if o.orient == "h":
            gr = (rc[0], o.c - g / 2, rc[2], o.c + g / 2)
        else:
            gr = (o.c - g / 2, rc[1], o.c + g / 2, rc[3])
        if o.kind in ("window", "balcony_door"):
            mb.add_box(gr[0], gr[1], z0 + o.sill, gr[2], gr[3], z0 + o.head, M["glass"], "glass")
            # frame
            f = 50.0
            if o.orient == "h":
                mb.add_box(rc[0], o.c - 30, z0 + o.sill, rc[0] + f, o.c + 30, z0 + o.head, M["handrail"], "frames")
                mb.add_box(rc[2] - f, o.c - 30, z0 + o.sill, rc[2], o.c + 30, z0 + o.head, M["handrail"], "frames")
            else:
                mb.add_box(o.c - 30, rc[1], z0 + o.sill, o.c + 30, rc[1] + f, z0 + o.head, M["handrail"], "frames")
                mb.add_box(o.c - 30, rc[3] - f, z0 + o.sill, o.c + 30, rc[3], z0 + o.head, M["handrail"], "frames")
        elif o.kind == "door":
            if o.face:      # glazed main entrance door
                mb.add_box(gr[0], gr[1], z0, gr[2], gr[3], z0 + o.head, M["glass"], "glass")
                mid = o.mid
                if o.orient == "h":
                    mb.add_box(mid - 40, o.c - 40, z0, mid + 40, o.c + 40, z0 + o.head, M["door"], "doors")
                else:
                    mb.add_box(o.c - 40, mid - 40, z0, o.c + 40, mid + 40, z0 + o.head, M["door"], "doors")
            else:           # closed timber leaf
                mb.add_box(gr[0], gr[1], z0, gr[2], gr[3], z0 + o.head, M["door"], "doors")

    # ------------------------------------------------------------------------------
    def _slabs_and_balconies(self) -> None:
        p, mb = self.p, self.mb
        L, B = p.length, p.breadth
        t = p.slab_thickness
        X0, Y0, X1, Y1 = self.typical.bounds
        ring = [(0, 0, L, Y0), (0, B - Y0, L, B), (0, Y0, X0, B - Y0), (L - X0, Y0, L, B - Y0)]
        # ground slab / plinth over the whole footprint
        mb.add_box(0, 0, -t, L, B, 0, M["slab"], "slabs")
        for i in range(1, p.floors):
            z = i * p.floor_height
            for r in ring:
                mb.add_box(r[0], r[1], z - t, r[2], r[3], z, M["slab"], "slabs")
            if self.typical.source == "detected":      # no stair/lift voids known: full-footprint slab
                mb.add_box(0, 0, z - t, L, B, z, M["slab"], "slabs")
            else:
                for room in self.typical.rooms:
                    if room.type in ("stair", "lift"):
                        continue
                    mb.add_box(room.rect[0], room.rect[1], z - t, room.rect[2], room.rect[3], z, M["slab"], "slabs")
            for b in self.typical.balconies:
                x0, y0, x1, y1 = b.rect
                mb.add_box(x0, y0, z - 150, x1, y1, z, M["balcony"], "balconies")
                rh, rt = 1000.0, 50.0
                if b.face == "S":
                    edges = [(x0, y0, x1, y0 + rt), (x0, y0, x0 + rt, y1), (x1 - rt, y0, x1, y1)]
                else:
                    edges = [(x0, y1 - rt, x1, y1), (x0, y0, x0 + rt, y1), (x1 - rt, y0, x1, y1)]
                for e in edges:
                    mb.add_box(e[0], e[1], z, e[2], e[3], z + rh, M["railing"], "glass")
                    mb.add_box(e[0] - 10, e[1] - 10, z + rh, e[2] + 10, e[3] + 10, z + rh + 40, M["handrail"], "frames")

    def _lift(self) -> None:
        p, mb = self.p, self.mb
        lay = self.typical
        if not lay.lift:
            return
        x0, y0, x1, y1, h = lift_car_box(lay.lift)
        mb.add_box(x0, y0, 0, x1, y1, h, M["lift"], "lift")
        # lift shaft core: slightly thicker walls over the full height
        r = lay.lift
        t = p.outer_wall
        H = p.total_height
        for wr in ((r[0], r[1], r[2], r[1] + t / 2), (r[0], r[3] - t / 2, r[2], r[3]),
                   (r[0], r[1] + t / 2, r[0] + t / 2, r[3] - t / 2), (r[2] - t / 2, r[1] + t / 2, r[2], r[3] - t / 2)):
            mb.add_box(wr[0], wr[1], 0, wr[2], wr[3], H, M["lift"], "lift")

    # ------------------------------------------------------------------------------
    def _site(self) -> None:
        p, mb = self.p, self.mb
        s = site_layout(p)
        px0, py0, px1, py1 = s["plot"]
        mb.add_box(px0 - 3000, py0 - 3000, -400, px1 + 3000, py1 + 3000, -30, M["ground"], "ground")
        for rc, col, grp in ((s["aisle"], M["road"], "parking"), (s["driveway"], M["road"], "parking"),
                             (s["path"], M["path"], "parking")):
            mb.add_box(rc[0], rc[1], -30, rc[2], rc[3], -5, col, grp)
        for k, b in enumerate(s["bays"]):
            mb.add_box(b[0], b[1], -30, b[2], b[3], -10, M["parking"], "parking")
            for x in (b[0], b[2]):
                mb.add_box(x - 40, b[1], -10, x + 40, b[3], 0, M["line"], "parking")
            if k in (0, 2, 3):          # a few parked cars
                col = (M["car1"], M["car2"], M["car3"])[[0, 2, 3].index(k)]
                cx = (b[0] + b[2]) / 2
                mb.add_box(cx - 900, b[1] + 400, 150, cx + 900, b[3] - 400, 800, col, "cars")
                mb.add_box(cx - 800, b[1] + 1100, 800, cx + 800, b[3] - 1300, 1350, M["glass"], "cars")
        # compound wall with a gate opening
        g = s["gate"]
        wt, wh = 230.0, 1800.0
        mb.add_box(px0, py1 - wt, 0, px1, py1, wh, M["compound"], "compound")
        mb.add_box(px0, py0, 0, px0 + wt, py1, wh, M["compound"], "compound")
        mb.add_box(px1 - wt, py0, 0, px1, py1, wh, M["compound"], "compound")
        mb.add_box(px0, py0, 0, g[0], py0 + wt, wh, M["compound"], "compound")
        mb.add_box(g[2], py0, 0, px1, py0 + wt, wh, M["compound"], "compound")
        for gx in (g[0] - 150, g[2]):
            mb.add_box(gx, py0 - 80, 0, gx + 300, py0 + wt + 80, 2300, M["wall_accent"], "compound")
        for (tx, ty) in s["trees"]:
            mb.add_cylinder(tx, ty, 150, 0, 2400, M["trunk"], "landscape", sections=10)
            mb.add_sphere(tx, ty, 3300, 1300, M["leaf"], "landscape")
