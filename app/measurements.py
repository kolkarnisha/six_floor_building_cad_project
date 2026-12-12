"""Geometry core.

* ``Prim``            - a tiny 2D primitive that both the DXF writer and the PNG renderer consume
* ``Layout``          - rooms, walls, openings, balconies, columns of ONE floor
* ``build_layout``    - the parametric floor-plan generator (ground / typical)
* ``site_layout``     - plot, parking, driveway, trees
* ``compute_quantities`` / ``schedule_frames`` - areas, lengths, door/window/room schedules
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

import pandas as pd
from shapely.geometry import box as sbox
from shapely.ops import unary_union

from .variables import BuildingParams

Rect = Tuple[float, float, float, float]
TOL = 1.0


# ==========================================================================
# 2D primitives
# ==========================================================================
@dataclass
class Prim:
    kind: str                       # line | poly | rect | circle | arc | text | dim
    layer: str
    pts: list = field(default_factory=list)
    text: str = ""
    height: float = 0.0             # text height
    radius: float = 0.0
    a0: float = 0.0
    a1: float = 0.0
    closed: bool = False
    fill: bool = False
    rotation: float = 0.0
    align: str = "mc"               # m/b/t + l/c/r
    offset: float = 0.0             # dim line offset
    angle: float = 0.0              # dim angle (0 horizontal, 90 vertical)


def line(layer, p1, p2):
    return Prim("line", layer, [tuple(p1), tuple(p2)])


def rect(layer, x0, y0, x1, y1, fill=False):
    return Prim("rect", layer, [(min(x0, x1), min(y0, y1)), (max(x0, x1), max(y0, y1))], fill=fill)


def poly(layer, pts, closed=False, fill=False):
    return Prim("poly", layer, [tuple(p) for p in pts], closed=closed, fill=fill)


def circle(layer, c, r):
    return Prim("circle", layer, [tuple(c)], radius=r)


def text(layer, p, s, h=250.0, align="mc", rotation=0.0):
    return Prim("text", layer, [tuple(p)], text=s, height=h, align=align, rotation=rotation)


def dim(p1, p2, offset, angle=0.0, layer="DIMENSIONS", h=250.0):
    return Prim("dim", layer, [tuple(p1), tuple(p2)], offset=offset, angle=angle, height=h)


def shift(prims: List[Prim], dx: float, dy: float) -> List[Prim]:
    return [replace(p, pts=[(x + dx, y + dy) for x, y in p.pts]) for p in prims]


def bbox_of(prims: List[Prim]) -> Tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for p in prims:
        if p.kind == "text":
            w = len(p.text) * p.height * 0.62
            x, y = p.pts[0]
            h = p.height
            if p.align[1] == "l":
                xs += [x, x + w]
            elif p.align[1] == "r":
                xs += [x - w, x]
            else:
                xs += [x - w / 2, x + w / 2]
            ys += [y - h, y + h]
        elif p.kind in ("circle", "arc"):
            x, y = p.pts[0]
            xs += [x - p.radius, x + p.radius]
            ys += [y - p.radius, y + p.radius]
        elif p.kind == "dim":
            (x0, y0), (x1, y1) = p.pts
            if p.angle == 0:
                xs += [x0, x1]
                ys += [y0, y1, y0 + p.offset]
            else:
                xs += [x0, x1, x0 + p.offset]
                ys += [y0, y1]
        else:
            for x, y in p.pts:
                xs.append(x)
                ys.append(y)
    if not xs:
        return (0, 0, 1, 1)
    return (min(xs), min(ys), max(xs), max(ys))


# ==========================================================================
# Layout model
# ==========================================================================
@dataclass
class Room:
    name: str
    type: str
    rect: Rect
    unit: str = ""
    key: str = ""

    @property
    def w(self) -> float:
        return self.rect[2] - self.rect[0]

    @property
    def h(self) -> float:
        return self.rect[3] - self.rect[1]

    @property
    def area_m2(self) -> float:
        return self.w * self.h / 1e6

    @property
    def center(self) -> Tuple[float, float]:
        return ((self.rect[0] + self.rect[2]) / 2, (self.rect[1] + self.rect[3]) / 2)


@dataclass
class Wall:
    orient: str       # 'h' runs along X at y=c ; 'v' runs along Y at x=c
    c: float
    a: float
    b: float
    t: float
    exterior: bool = False


@dataclass
class Opening:
    kind: str         # door | opening | window | balcony_door
    orient: str
    c: float
    lo: float
    hi: float
    sill: float = 0.0
    head: float = 2100.0
    face: Optional[str] = None      # S N E W for exterior openings
    swing: int = 1                  # +1 / -1 perpendicular direction of the leaf
    double: bool = False
    room: str = ""
    mark: str = ""

    @property
    def width(self) -> float:
        return self.hi - self.lo

    @property
    def mid(self) -> float:
        return (self.lo + self.hi) / 2


@dataclass
class Balcony:
    rect: Rect
    face: str
    room: str = ""


@dataclass
class Layout:
    params: BuildingParams
    floor_type: str
    rooms: List[Room]
    walls: List[Wall]
    openings: List[Opening]
    balconies: List[Balcony]
    columns: List[Tuple[float, float]]
    grid_x: List[float]
    grid_y: List[float]
    bounds: Rect
    stair: Optional[Rect] = None
    lift: Optional[Rect] = None
    source: str = "generated"
    _pieces: Optional[List[Wall]] = field(default=None, repr=False)

    # -- wall pieces (walls with door/window gaps cut out) -------------------
    def pieces(self) -> List[Wall]:
        if self._pieces is not None:
            return self._pieces
        out: List[Wall] = []
        for w in self.walls:
            lo_ext, hi_ext = w.a - w.t / 2, w.b + w.t / 2
            cuts = []
            for o in self.openings:
                if o.orient == w.orient and abs(o.c - w.c) < TOL and o.hi > lo_ext and o.lo < hi_ext:
                    cuts.append((max(o.lo, lo_ext), min(o.hi, hi_ext)))
            cuts.sort()
            cur = lo_ext
            for c0, c1 in cuts:
                if c0 - cur > TOL:
                    out.append(Wall(w.orient, w.c, cur, c0, w.t, w.exterior))
                cur = max(cur, c1)
            if hi_ext - cur > TOL:
                out.append(Wall(w.orient, w.c, cur, hi_ext, w.t, w.exterior))
        self._pieces = out
        return out

    def wall_thickness_for(self, o: Opening) -> float:
        p = self.params
        return p.outer_wall if o.face else p.inner_wall

    def rooms_of_type(self, *types: str) -> List[Room]:
        return [r for r in self.rooms if r.type in types]


def wall_rect(w: Wall) -> Rect:
    if w.orient == "h":
        return (w.a, w.c - w.t / 2, w.b, w.c + w.t / 2)
    return (w.c - w.t / 2, w.a, w.c + w.t / 2, w.b)


def opening_rect(o: Opening, t: float) -> Rect:
    if o.orient == "h":
        return (o.lo, o.c - t / 2, o.hi, o.c + t / 2)
    return (o.c - t / 2, o.lo, o.c + t / 2, o.hi)


def _w(o_orient: str, c: float, u: float, v: float) -> Tuple[float, float]:
    return (u, c + v) if o_orient == "h" else (c + v, u)


def door_prims(o: Opening, layer: str = "DOORS") -> List[Prim]:
    """Door leaf lines and swing arcs (a gap for kind == 'opening')."""
    prims: List[Prim] = []
    if o.kind != "door":
        return prims
    leaves = [(o.lo, o.hi, "lo")] if not o.double else [(o.lo, o.mid, "lo"), (o.mid, o.hi, "hi")]
    s = o.swing
    for u0, u1, hinge in leaves:
        wl = u1 - u0
        hu = u0 if hinge == "lo" else u1
        fu = u1 if hinge == "lo" else u0
        h = _w(o.orient, o.c, hu, 0)
        tip = _w(o.orient, o.c, hu, s * wl)
        closed = _w(o.orient, o.c, fu, 0)
        prims.append(line(layer, h, tip))
        a_tip = math.degrees(math.atan2(tip[1] - h[1], tip[0] - h[0])) % 360
        a_cl = math.degrees(math.atan2(closed[1] - h[1], closed[0] - h[0])) % 360
        cross = (tip[0] - h[0]) * (closed[1] - h[1]) - (tip[1] - h[1]) * (closed[0] - h[0])
        start, end = (a_tip, a_cl) if cross > 0 else (a_cl, a_tip)
        prims.append(Prim("arc", layer, [h], radius=wl, a0=start, a1=end))
    return prims


def window_prims(o: Opening, t: float, layer: str = "WINDOWS") -> List[Prim]:
    prims: List[Prim] = []
    for v in (-t / 2, -t / 6, t / 6, t / 2):
        prims.append(line(layer, _w(o.orient, o.c, o.lo, v), _w(o.orient, o.c, o.hi, v)))
    for u in (o.lo, o.hi):
        prims.append(line(layer, _w(o.orient, o.c, u, -t / 2), _w(o.orient, o.c, u, t / 2)))
    if o.kind == "balcony_door":
        m = o.mid
        prims.append(line(layer, _w(o.orient, o.c, m, -t / 2), _w(o.orient, o.c, m, t / 2)))
    return prims


# ==========================================================================
# Floor-plan generator
# ==========================================================================
def _shared_edge(a: Rect, b: Rect) -> Optional[Tuple[str, float, float, float]]:
    for ra, rb in ((a, b), (b, a)):
        if abs(ra[2] - rb[0]) < TOL:
            lo, hi = max(ra[1], rb[1]), min(ra[3], rb[3])
            if hi - lo > TOL:
                return ("v", ra[2], lo, hi)
        if abs(ra[3] - rb[1]) < TOL:
            lo, hi = max(ra[0], rb[0]), min(ra[2], rb[2])
            if hi - lo > TOL:
                return ("h", ra[3], lo, hi)
    return None


def _merge(ivs: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    ivs = sorted(ivs)
    out: List[List[float]] = []
    for a, b in ivs:
        if out and a <= out[-1][1] + TOL:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _fill_spans(coords: List[float], max_span: float = 7500.0, min_gap: float = 1500.0) -> List[float]:
    coords = sorted(coords)
    cleaned: List[float] = []
    for c in coords:
        if not cleaned or c - cleaned[-1] >= min_gap:
            cleaned.append(c)
    out: List[float] = []
    for i, c in enumerate(cleaned):
        out.append(c)
        if i + 1 < len(cleaned):
            span = cleaned[i + 1] - c
            n = int(math.ceil(span / max_span))
            for k in range(1, n):
                out.append(c + span * k / n)
    return out


WINDOW_SPEC = {   # type: (width, sill, head)
    "living": (1800, 900, 2100), "master": (1500, 900, 2100), "bedroom": (1500, 900, 2100),
    "kitchen": (1200, 1000, 2100), "dining": (1500, 900, 2100), "toilet": (600, 1500, 2100),
    "corridor": (1200, 900, 2100), "lounge": (2400, 900, 2100),
}


def _unit_rooms(tag: str, rect: Rect, side: str, mirror: bool):
    """Return (rooms, door_specs) for one apartment.  side = 'south' | 'north'."""
    x0, y0, x1, y1 = rect
    w, d = x1 - x0, y1 - y0
    dn = d * 0.40
    if side == "south":
        near, far = (y1 - dn, y1), (y0, y1 - dn)
    else:
        near, far = (y0, y0 + dn), (y0 + dn, y1)

    def fx(a, b):
        return (x0 + a * w, x0 + b * w) if not mirror else (x1 - b * w, x1 - a * w)

    def mk(key, name, typ, xr, yr):
        return Room(name, typ, (xr[0], yr[0], xr[1], yr[1]), unit=tag, key=f"{tag}-{key}")

    rooms = [
        mk("toilet_a", "TOILET", "toilet", fx(0.00, 0.18), near),
        mk("kitchen", "KITCHEN", "kitchen", fx(0.18, 0.44), near),
        mk("dining", "DINING / ENTRY", "dining", fx(0.44, 0.82), near),
        mk("toilet_b", "TOILET", "toilet", fx(0.82, 1.00), near),
        mk("master", "MASTER BED", "master", fx(0.00, 0.30), far),
        mk("living", "LIVING", "living", fx(0.30, 0.70), far),
        mk("bed2", "BED 2", "bedroom", fx(0.70, 1.00), far),
    ]
    k = lambda s: f"{tag}-{s}"
    doors = [  # (room_a, room_b, width, kind, swing_into)
        (k("dining"), "corridor", 1000, "door", "a"),      # unit entrance door
        (k("kitchen"), k("dining"), 1000, "opening", "b"),
        (k("living"), k("dining"), 1500, "opening", "b"),
        (k("master"), k("living"), 900, "door", "a"),
        (k("master"), k("toilet_a"), 800, "door", "a"),
        (k("bed2"), k("living"), 900, "door", "a"),
        (k("bed2"), k("toilet_b"), 800, "door", "a"),
    ]
    return rooms, doors


def build_layout(params: BuildingParams, floor_type: str = "typical") -> Layout:
    """floor_type: 'ground' or 'typical'."""
    p = params.validate()
    ground = floor_type == "ground"
    o = p.outer_wall / 2
    L, B = p.length, p.breadth
    X0, Y0, X1, Y1 = o, o, L - o, B - o
    cx = L / 2
    cw = p.corridor_width
    ds = (Y1 - Y0 - cw) / 2
    cy0, cy1 = Y0 + ds, Y0 + ds + cw

    core_w = p.stair_width + p.lift_width
    sx0 = cx - core_w / 2
    sx1 = sx0 + p.stair_width
    lx1 = sx1 + p.lift_width
    lobby_w = max(6000.0, p.entrance_width + 3000)
    lb0, lb1 = cx - lobby_w / 2, cx + lobby_w / 2
    sd, ld = p.stair_depth, p.lift_depth
    top = max(sd, ld)

    rooms: List[Room] = []
    door_specs: list = []

    for tag, rc, side, mirror in (
        ("A", (X0, Y0, lb0, cy0), "south", False),
        ("B", (lb1, Y0, X1, cy0), "south", True),
        ("C", (X0, cy1, sx0, Y1), "north", False),
        ("D", (lx1, cy1, X1, Y1), "north", True),
    ):
        r, d = _unit_rooms(tag, rc, side, mirror)
        rooms += r
        door_specs += d

    lobby = Room("ENTRANCE LOBBY" if ground else "COMMON LOUNGE", "lobby" if ground else "lounge",
                 (lb0, Y0, lb1, cy0), key="lobby")
    corridor = Room("CORRIDOR", "corridor", (X0, cy0, X1, cy1), key="corridor")
    stair = Room("STAIRCASE", "stair", (sx0, cy1, sx1, cy1 + sd), key="stair")
    lift = Room("LIFT", "lift", (sx1, cy1, lx1, cy1 + ld), key="lift")
    rooms += [lobby, corridor, stair, lift]
    if sd < top:
        rooms.append(Room("DUCT", "duct", (sx0, cy1 + sd, sx1, cy1 + top), key="duct1"))
    if ld < top:
        rooms.append(Room("DUCT", "duct", (sx1, cy1 + ld, lx1, cy1 + top), key="duct2"))
    rooms.append(Room("SERVICE / DUCT", "duct", (sx0, cy1 + top, lx1, Y1), key="duct3"))

    door_specs += [
        ("lobby", "corridor", min(p.entrance_width, 2000), "door", "b", True),
        ("stair", "corridor", 1200, "opening", "a"),
        ("lift", "corridor", 1100, "opening", "a"),
    ]
    by_key = {r.key: r for r in rooms}

    openings: List[Opening] = []
    n_door = 0
    for spec in door_specs:
        ka, kb, width, kind, swing_into = spec[:5]
        dbl = len(spec) > 5 and spec[5]
        ra, rb = by_key[ka], by_key[kb]
        e = _shared_edge(ra.rect, rb.rect)
        if not e:
            continue
        orient, c, lo, hi = e
        mid = (lo + hi) / 2
        width = min(width, hi - lo - 300)
        tgt = ra if swing_into == "a" else rb
        tc = tgt.center[1] if orient == "h" else tgt.center[0]
        swing = 1 if tc > c else -1
        n_door += 1
        openings.append(Opening(kind, orient, c, mid - width / 2, mid + width / 2, 0, 2100, None, swing, dbl,
                                room=ra.name, mark=f"D{n_door}" if kind == "door" else f"O{n_door}"))

    if ground:   # main entrance in the south wall
        ew = p.entrance_width
        openings.append(Opening("door", "h", Y0, cx - ew / 2, cx + ew / 2, 0, 2400, "S", 1, True,
                                room="ENTRANCE LOBBY", mark="MD"))

    # ---- walls from room edges -------------------------------------------------
    groups: Dict[Tuple[str, float], List[Tuple[float, float]]] = defaultdict(list)
    for r in rooms:
        x0, y0, x1, y1 = r.rect
        groups[("h", round(y0, 1))].append((x0, x1))
        groups[("h", round(y1, 1))].append((x0, x1))
        groups[("v", round(x0, 1))].append((y0, y1))
        groups[("v", round(x1, 1))].append((y0, y1))
    walls: List[Wall] = []
    for (orient, c), ivs in groups.items():
        ext = (orient == "h" and (abs(c - Y0) < TOL or abs(c - Y1) < TOL)) or \
              (orient == "v" and (abs(c - X0) < TOL or abs(c - X1) < TOL))
        for a, b in _merge(ivs):
            walls.append(Wall(orient, c, a, b, p.outer_wall if ext else p.inner_wall, ext))

    # ---- windows / balconies --------------------------------------------------
    balconies: List[Balcony] = []
    n_win = 0
    skip_types = {"stair", "lift", "duct"}
    for r in rooms:
        if r.type in skip_types or (ground and r.type == "lobby"):
            continue
        x0, y0, x1, y1 = r.rect
        edges = []
        if abs(y0 - Y0) < TOL:
            edges.append(("S", "h", Y0, x0, x1))
        if abs(y1 - Y1) < TOL:
            edges.append(("N", "h", Y1, x0, x1))
        if abs(x0 - X0) < TOL:
            edges.append(("W", "v", X0, y0, y1))
        if abs(x1 - X1) < TOL:
            edges.append(("E", "v", X1, y0, y1))
        for face, orient, c, lo, hi in edges:
            seg = hi - lo
            wspec = WINDOW_SPEC.get(r.type, (1200, 900, 2100))
            if r.type == "living" and not ground and face in ("S", "N"):
                bd = p.balcony_depth
                bx0, bx1 = lo + 300, hi - 300
                brect = (bx0, -bd, bx1, 0.0) if face == "S" else (bx0, B, bx1, B + bd)
                balconies.append(Balcony(brect, face, r.name))
                wd = min(2400, seg * 0.7)
                n_win += 1
                openings.append(Opening("balcony_door", orient, c, (lo + hi) / 2 - wd / 2, (lo + hi) / 2 + wd / 2,
                                        0, 2100, face, 1, False, r.name, f"W{n_win}"))
                continue
            n = max(1, int(seg // 4000)) if r.type in ("living", "master", "bedroom") else 1
            wd = min(wspec[0], seg * 0.6 / n)
            for i in range(n):
                m = lo + seg * (i + 0.5) / n
                n_win += 1
                openings.append(Opening("window", orient, c, m - wd / 2, m + wd / 2, wspec[1], wspec[2],
                                        face, 1, False, r.name, f"W{n_win}"))

    # ---- structural grid ----------------------------------------------------------
    gx = _fill_spans([X0, lb0, sx0, lb1, X1])
    gy = _fill_spans([Y0, cy0, cy1, Y1])
    columns = [(x, y) for x in gx for y in gy]

    return Layout(p, floor_type, rooms, walls, openings, balconies, columns, gx, gy, (X0, Y0, X1, Y1),
                  stair=stair.rect, lift=lift.rect)


# ==========================================================================
# Site layout
# ==========================================================================
def site_layout(p: BuildingParams) -> dict:
    L, B = p.length, p.breadth
    plot = (-p.setback_side, -p.setback_front, L + p.setback_side, B + p.setback_rear)
    cx = L / 2
    aisle = (plot[0] + 500, -p.setback_front + 5500, plot[2] - 500, -1500.0)
    bays = []
    bw, bd = 2500.0, 5000.0
    n = min(p.parking_bays, int((L - 6000) // bw))
    x = 2000.0
    for _ in range(n):
        bays.append((x, -p.setback_front + 500, x + bw, -p.setback_front + 500 + bd))
        x += bw
    gate_w = 4500.0
    gx0 = L - 2000 - gate_w
    gate = (gx0, plot[1], gx0 + gate_w, plot[1] + 1)
    driveway = (gx0, -p.setback_front, gx0 + gate_w, aisle[1])
    path = (cx - 1000, aisle[3], cx + 1000, 0.0)
    trees = []
    ty = 2500.0
    while ty < B:
        trees.append((-p.setback_side / 2, ty))
        trees.append((L + p.setback_side / 2, ty))
        ty += 5000
    tx = 3000.0
    while tx < L:
        trees.append((tx, B + p.setback_rear / 2))
        tx += 5000
    return dict(plot=plot, aisle=aisle, bays=bays, gate=gate, driveway=driveway, path=path, trees=trees)


# ==========================================================================
# Quantities and schedules
# ==========================================================================
def compute_quantities(p: BuildingParams, ground: Layout, typical: Layout) -> dict:
    footprint = unary_union([sbox(0, 0, p.length, p.breadth)])
    balc = unary_union([sbox(*b.rect) for b in typical.balconies]) if typical.balconies else None
    fh, st = p.floor_height, p.slab_thickness

    def lay_stats(lay: Layout) -> dict:
        carpet = sum(r.area_m2 for r in lay.rooms if r.type not in ("stair", "lift", "duct", "corridor"))
        circ = sum(r.area_m2 for r in lay.rooms if r.type in ("corridor", "stair", "lift", "lobby", "lounge"))
        outer_len = sum((w.b - w.a) for w in lay.walls if w.exterior) / 1000
        inner_len = sum((w.b - w.a) for w in lay.walls if not w.exterior) / 1000
        return dict(carpet=carpet, circulation=circ, outer_len=outer_len, inner_len=inner_len,
                    doors=sum(1 for o in lay.openings if o.kind == "door"),
                    windows=sum(1 for o in lay.openings if o.kind in ("window", "balcony_door")))

    g, t = lay_stats(ground), lay_stats(typical)
    n_typ = p.floors - 1
    wall_vol = (g["outer_len"] * p.outer_wall / 1000 + g["inner_len"] * p.inner_wall / 1000) * (fh - st) / 1000
    wall_vol += n_typ * (t["outer_len"] * p.outer_wall / 1000 + t["inner_len"] * p.inner_wall / 1000) * (fh - st) / 1000
    foot_m2 = footprint.area / 1e6
    return {
        "length_mm": p.length, "breadth_mm": p.breadth, "floors": p.floors,
        "floor_height_mm": fh, "roof_height_mm": p.roof_height,
        "building_height_m": round(p.total_height / 1000, 3),
        "overall_height_with_parapet_m": round(p.overall_height / 1000, 3),
        "footprint_m2": round(foot_m2, 2),
        "balcony_area_per_typical_floor_m2": round(balc.area / 1e6, 2) if balc is not None else 0.0,
        "total_built_up_area_m2": round(foot_m2 * p.floors + (balc.area / 1e6 * n_typ if balc is not None else 0), 2),
        "carpet_area_ground_m2": round(g["carpet"], 2),
        "carpet_area_typical_m2": round(t["carpet"], 2),
        "carpet_area_total_m2": round(g["carpet"] + n_typ * t["carpet"], 2),
        "outer_wall_length_per_floor_m": round(t["outer_len"], 2),
        "inner_wall_length_per_floor_m": round(t["inner_len"], 2),
        "wall_volume_m3": round(wall_vol, 2),
        "slab_volume_m3": round(foot_m2 * st / 1000 * (p.floors + 1), 2),
        "doors_ground": g["doors"], "doors_typical": t["doors"],
        "windows_ground": g["windows"], "windows_typical": t["windows"],
        "doors_total": g["doors"] + n_typ * t["doors"],
        "windows_total": g["windows"] + n_typ * t["windows"],
        "columns_per_floor": len(typical.columns),
        "stair_mm": [p.stair_width, p.stair_depth], "lift_mm": [p.lift_width, p.lift_depth],
    }


def schedule_frames(p: BuildingParams, ground: Layout, typical: Layout) -> Dict[str, pd.DataFrame]:
    rooms, doors, windows = [], [], []
    for lay, label in ((ground, "Ground"), (typical, "Typical (1-%d)" % (p.floors - 1))):
        for r in lay.rooms:
            rooms.append(dict(floor=label, unit=r.unit, room=r.name, type=r.type,
                              width_mm=round(r.w), depth_mm=round(r.h), area_m2=round(r.area_m2, 2)))
        for o in lay.openings:
            row = dict(floor=label, mark=o.mark, room=o.room, kind=o.kind, width_mm=round(o.width),
                       sill_mm=o.sill, head_mm=o.head, face=o.face or "internal")
            (doors if o.kind in ("door", "opening") else windows).append(row)
    return {"rooms": pd.DataFrame(rooms), "doors": pd.DataFrame(doors), "windows": pd.DataFrame(windows)}
