"""DXF generation with ezdxf.

Geometry for every sheet (site, plans, 4 elevations, section) is first produced as
backend-neutral primitives (``Prim``) and then emitted to DXF here, or painted to PNG by
``rendering/render_2d.py``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment

from ..config import settings
from ..measurements import (Layout, Prim, bbox_of, build_layout, circle, dim, line, poly, rect, shift,
                            site_layout, text)
from ..variables import LAYERS, BuildingParams
from . import floor_generator, room_generator
from .staircase_generator import stair_steps

ALIGN = {
    "ml": TextEntityAlignment.MIDDLE_LEFT, "mc": TextEntityAlignment.MIDDLE_CENTER,
    "mr": TextEntityAlignment.MIDDLE_RIGHT, "bl": TextEntityAlignment.BOTTOM_LEFT,
    "bc": TextEntityAlignment.BOTTOM_CENTER, "br": TextEntityAlignment.BOTTOM_RIGHT,
    "tl": TextEntityAlignment.TOP_LEFT, "tc": TextEntityAlignment.TOP_CENTER,
    "tr": TextEntityAlignment.TOP_RIGHT,
}
LINETYPE = {"-": "CONTINUOUS", "--": "DASHED", "-.": "DASHDOT"}


# ==========================================================================
# Site layout sheet
# ==========================================================================
def site_primitives(p: BuildingParams) -> List[Prim]:
    s = site_layout(p)
    L, B = p.length, p.breadth
    px0, py0, px1, py1 = s["plot"]
    out: List[Prim] = []
    # parking / roads / paths
    out.append(rect("ROAD", *s["aisle"], fill=True))
    out.append(rect("ROAD", *s["driveway"], fill=True))
    out.append(rect("ROAD", *s["path"], fill=True))
    for i, b in enumerate(s["bays"], 1):
        out.append(rect("PARKING", *b, fill=False))
        out.append(text("PARKING", ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), f"P{i}", 300))
    # landscape
    for (tx, ty) in s["trees"]:
        out.append(circle("LANDSCAPE", (tx, ty), 1100))
        out.append(circle("LANDSCAPE", (tx, ty), 150))
    # boundary + setback
    out.append(rect("SITE", px0, py0, px1, py1))
    out.append(rect("SITE", px0 + 230, py0 + 230, px1 - 230, py1 - 230))
    out.append(rect("SETBACK", 0, 0, L, B))
    out.append(rect("SITE", 0, 0, L, B, fill=True))
    # building footprint
    t = p.outer_wall
    out.append(rect("WALL-OUTER", 0, 0, L, t, fill=True))
    out.append(rect("WALL-OUTER", 0, B - t, L, B, fill=True))
    out.append(rect("WALL-OUTER", 0, t, t, B - t, fill=True))
    out.append(rect("WALL-OUTER", L - t, t, L, B - t, fill=True))
    out.append(text("ROOM-TEXT", (L / 2, B / 2 + 700), "PROPOSED BUILDING", 700))
    out.append(text("ROOM-TEXT", (L / 2, B / 2 - 400), f"GROUND + {p.floors - 1} FLOORS", 480))
    out.append(text("ROOM-TEXT", (L / 2, B / 2 - 1200),
                    f"{p.length / 1000:.1f} m x {p.breadth / 1000:.1f} m  |  H = {p.total_height / 1000:.2f} m", 380))
    # entrance + gate marks
    cx = L / 2
    out.append(text("ANNOTATION", (cx + 1300, -750), "MAIN ENTRANCE", 260, align="ml"))
    g = s["gate"]
    out.append(line("SITE", (g[0], g[1]), (g[2], g[1])))
    out.append(text("ANNOTATION", ((g[0] + g[2]) / 2, g[1] + 600), "GATE", 300))
    out.append(text("ANNOTATION", ((s["driveway"][0] + s["driveway"][2]) / 2, (s["driveway"][1] + s["driveway"][3]) / 2), "DRIVEWAY", 300))
    out.append(text("PARKING", ((s["bays"][0][0] if s["bays"] else 0) + 1500, s["aisle"][3] - 900), "PARKING AREA / AISLE", 300, align="ml"))
    out.append(text("SITE", (px0 + 600, py1 - 600), "SITE BOUNDARY", 300, align="ml"))
    out.append(text("SETBACK", (L - 300, B + 500), "BUILDING LINE", 240, align="mr"))
    # dimensions
    out.append(dim((px0, py0), (px1, py0), -1800, h=350))
    out.append(dim((px0, py0), (px0, py1), -1800, angle=90, h=350))
    out.append(dim((px0, py0), (px0, 0), 1500, angle=90, h=300))
    out.append(dim((0, B), (0, py1), 1500, angle=90, h=300))
    out.append(dim((px0, B), (0, B), 1200, h=300))
    out.append(dim((L, B), (px1, B), 1200, h=300))
    out += room_generator.north_arrow(px1 + 3200, py1 - 2500, 900)
    out += room_generator.title_block((px0 + px1) / 2, py0 - 4400, "SITE LAYOUT PLAN",
                                      f"PLOT {(px1 - px0) / 1000:.1f} x {(py1 - py0) / 1000:.1f} m", "1:200")
    return out


# ==========================================================================
# Elevations
# ==========================================================================
FACES = {"S": "FRONT ELEVATION (SOUTH)", "N": "REAR ELEVATION (NORTH)",
         "W": "LEFT ELEVATION (WEST)", "E": "RIGHT ELEVATION (EAST)"}


def _u_range(face: str, lo: float, hi: float, L: float, B: float) -> Tuple[float, float]:
    if face == "S" or face == "E":
        return (lo, hi)
    if face == "N":
        return (L - hi, L - lo)
    return (B - hi, B - lo)       # W


def elevation_primitives(p: BuildingParams, ground: Layout, typical: Layout, face: str) -> List[Prim]:
    L, B = p.length, p.breadth
    W = L if face in ("S", "N") else B
    fh, n = p.floor_height, p.floors
    H = p.total_height
    PH = p.roof_height
    out: List[Prim] = []

    # ground + building body
    out.append(line("GROUND", (-3500, 0), (W + 3500, 0)))
    for k in range(0, int((W + 7000) // 600) + 1):
        x = -3500 + k * 600
        out.append(line("ELEV-DETAIL", (x, 0), (x - 250, -250)))
    out.append(rect("ELEV-OUTLINE", 0, 0, W, H))
    out.append(rect("ELEV-OUTLINE", -60, H, W + 60, H + PH))
    out.append(line("ELEV-DETAIL", (0, H + 120), (W, H + 120)))
    # stair / lift headroom
    if typical.stair and typical.lift:
        xs0, xs1 = typical.stair[0], typical.lift[2]
        ys0, ys1 = typical.stair[1], typical.lift[3]
        if face in ("S", "N"):
            a, b = _u_range(face, xs0, xs1, L, B)
        else:
            a, b = _u_range(face, typical.stair[1], typical.stair[3], L, B)
        out.append(rect("ELEV-OUTLINE", a, H, b, H + p.headroom_height))
        out.append(rect("ELEV-OUTLINE", a - 150, H + p.headroom_height, b + 150, H + p.headroom_height + 150))
    # floor lines
    for i in range(1, n):
        out.append(line("ELEV-FLOOR", (0, i * fh), (W, i * fh)))
        out.append(rect("ELEV-DETAIL", 0, i * fh - 150, W, i * fh + 0))
    # openings
    for i in range(n):
        lay = ground if i == 0 else typical
        z0 = i * fh
        for o in lay.openings:
            if o.face != face:
                continue
            a, b = _u_range(face, o.lo, o.hi, L, B)
            sill, head = o.sill, o.head
            out.append(rect("ELEV-GLASS", a, z0 + sill, b, z0 + head, fill=True))
            out.append(rect("ELEV-DETAIL", a, z0 + sill, b, z0 + head))
            out.append(line("ELEV-DETAIL", ((a + b) / 2, z0 + sill), ((a + b) / 2, z0 + head)))
            if o.kind == "window":
                out.append(rect("ELEV-DETAIL", a - 60, z0 + sill - 60, b + 60, z0 + sill))
            if o.kind == "door":
                out.append(text("ELEV-DETAIL", ((a + b) / 2, z0 + head + 220), "ENTRANCE", 200))
        # balconies
        if i > 0:
            for bc in lay.balconies:
                x0, y0, x1, y1 = bc.rect
                if face in ("S", "N"):
                    if bc.face != face:
                        continue
                    a, b = _u_range(face, x0, x1, L, B)
                    out.append(rect("BALCONY", a, z0 - 150, b, z0, fill=True))
                    out.append(rect("BALCONY", a, z0, b, z0 + 1000))
                    for k in range(1, int((b - a) // 300)):
                        out.append(line("ELEV-DETAIL", (a + k * 300, z0), (a + k * 300, z0 + 1000)))
                    out.append(line("BALCONY", (a, z0 + 1000), (b, z0 + 1000)))
                else:
                    a, b = _u_range(face, y0, y1, L, B)
                    out.append(rect("BALCONY", a, z0 - 150, b, z0, fill=True))
                    out.append(rect("BALCONY", a, z0, b, z0 + 1000))
    # level markers & dims
    for i in range(n + 1):
        z = i * fh
        lab = "GF" if i == 0 else ("ROOF" if i == n else f"{i}F")
        out.append(line("DIMENSIONS", (-1700, z), (-300, z)))
        out.append(poly("DIMENSIONS", [(-1000, z), (-1250, z + 220), (-750, z + 220)], closed=True, fill=True))
        out.append(text("DIMENSIONS", (-1750, z + 120), f"+{z / 1000:.3f}  {lab}", 230, align="br"))
    out.append(dim((W, 0), (W, H), 1800 + 600, angle=90, h=300))
    out.append(dim((W, H), (W, H + PH), 1800 + 600, angle=90, h=250))
    out.append(dim((0, 0), (W, 0), -1500 - 600, h=300))
    for i in range(n):
        out.append(dim((W, i * fh), (W, (i + 1) * fh), 900, angle=90, h=230))
    out.append(text("TITLE", (W / 2, -3600), FACES[face], 600))
    out.append(line("TITLE", (W / 2 - 5200, -4100), (W / 2 + 5200, -4100)))
    out.append(text("TITLE", (W / 2, -4600), "SCALE 1:100", 250))
    return out


# ==========================================================================
# Section A-A  (cut at x = L/2, looking west)
# ==========================================================================
def section_primitives(p: BuildingParams, ground: Layout, typical: Layout) -> List[Prim]:
    L, B = p.length, p.breadth
    cx = L / 2
    fh, n, st = p.floor_height, p.floors, p.slab_thickness
    H = p.total_height
    out: List[Prim] = []
    out.append(line("GROUND", (-3500, 0), (B + 3500, 0)))
    for k in range(0, int((B + 7000) // 600) + 1):
        x = -3500 + k * 600
        out.append(line("ELEV-DETAIL", (x, 0), (x - 250, -250)))

    # footings under exterior walls
    for a, b in ((0, p.outer_wall), (B - p.outer_wall, B)):
        out.append(rect("FOUNDATION", a - 400, -1500, b + 400, -300, fill=True))
        out.append(rect("FOUNDATION", a, -300, b, 0, fill=True))

    def cut_slab_intervals(lay: Layout, exclude=("stair", "lift")):
        ivs = []
        for r in lay.rooms:
            x0, y0, x1, y1 = r.rect
            if x0 < cx < x1 and r.type not in exclude:
                ivs.append((y0, y1))
        ivs.sort()
        merged: List[List[float]] = []
        for a, b in ivs:
            if merged and a <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        return merged

    # slabs
    for i in range(0, n + 1):
        z = i * fh
        if i == 0:
            out.append(rect("SECTION-CUT", 0, z - st, B, z, fill=True))
        elif i == n:
            for a, b in cut_slab_intervals(typical, exclude=("lift",)):
                out.append(rect("SECTION-CUT", a, z - st, b, z, fill=True))
            out.append(rect("SECTION-CUT", 0, z - st, p.outer_wall, z, fill=True))
            out.append(rect("SECTION-CUT", B - p.outer_wall, z - st, B, z, fill=True))
        else:
            for a, b in cut_slab_intervals(typical):
                out.append(rect("SECTION-CUT", a - p.outer_wall / 2 if a < 1 else a, z - st, b, z, fill=True))
            out.append(rect("SECTION-CUT", 0, z - st, p.outer_wall, z, fill=True))
            out.append(rect("SECTION-CUT", B - p.outer_wall, z - st, B, z, fill=True))

    # walls cut by the plane + sills / lintels
    for i in range(n):
        lay = ground if i == 0 else typical
        z0, z1 = i * fh, (i + 1) * fh - st
        for w in lay.pieces():
            if w.orient == "h" and w.a < cx < w.b:
                out.append(rect("SECTION-CUT", w.c - w.t / 2, z0, w.c + w.t / 2, z1, fill=True))
        for o in lay.openings:
            if o.orient == "h" and o.lo < cx < o.hi:
                t = lay.wall_thickness_for(o)
                if o.sill > 0:
                    out.append(rect("SECTION-CUT", o.c - t / 2, z0, o.c + t / 2, z0 + o.sill, fill=True))
                out.append(rect("SECTION-CUT", o.c - t / 2, z0 + o.head, o.c + t / 2, z1, fill=True))
        # stair flights cut by the plane
        if lay.stair and lay.stair[0] < cx < lay.stair[2]:
            for (x0, y0, x1, y1, top) in stair_steps(lay.stair, fh):
                if x0 < cx < x1:
                    out.append(rect("STAIRS", y0, z0, y1, z0 + top))
                    out.append(line("STAIRS", (y0, z0 + top), (y1, z0 + top)))
        # room labels
        for r in lay.rooms:
            x0, y0, x1, y1 = r.rect
            if x0 < cx < x1 and r.type in ("lobby", "lounge", "corridor", "stair", "duct"):
                out.append(text("ROOM-TEXT", ((y0 + y1) / 2, z0 + 1500), r.name, 210))

    # roof parapet + headroom
    out.append(rect("SECTION-CUT", 0, H, p.outer_wall, H + p.roof_height, fill=True))
    out.append(rect("SECTION-CUT", B - p.outer_wall, H, B, H + p.roof_height, fill=True))
    if typical.stair:
        sy0, sy1 = typical.stair[1], typical.stair[3]
        hh = p.headroom_height
        out.append(rect("SECTION-CUT", sy0 - p.outer_wall / 2, H, sy0 + p.outer_wall / 2, H + hh, fill=True))
        out.append(rect("SECTION-CUT", sy1 - p.outer_wall / 2, H, sy1 + p.outer_wall / 2, H + hh, fill=True))
        out.append(rect("SECTION-CUT", sy0 - 150, H + hh, sy1 + 150, H + hh + 150, fill=True))
        out.append(text("ANNOTATION", ((sy0 + sy1) / 2, H + hh + 600), "STAIR HEADROOM", 230))

    # level marks and dimensions
    for i in range(n + 1):
        z = i * fh
        lab = "GF" if i == 0 else ("ROOF" if i == n else f"{i}F")
        out.append(line("DIMENSIONS", (-1700, z), (-300, z)))
        out.append(poly("DIMENSIONS", [(-1000, z), (-1250, z + 220), (-750, z + 220)], closed=True, fill=True))
        out.append(text("DIMENSIONS", (-1750, z + 120), f"+{z / 1000:.3f}  {lab}", 230, align="br"))
    out.append(dim((B, 0), (B, H), 2400, angle=90, h=300))
    out.append(dim((0, 0), (B, 0), -2100, h=300))
    for i in range(n):
        out.append(dim((B, i * fh), (B, (i + 1) * fh), 900, angle=90, h=230))
    out.append(text("TITLE", (B / 2, -4200), "SECTION A-A", 600))
    out.append(line("TITLE", (B / 2 - 2600, -4700), (B / 2 + 2600, -4700)))
    out.append(text("TITLE", (B / 2, -5200), "CUT AT MID-LENGTH  |  SCALE 1:100", 250))
    return out


# ==========================================================================
# Sheet assembly
# ==========================================================================
def build_sheets(p: BuildingParams, ground: Layout, typical: Layout) -> Dict[str, List[Prim]]:
    sheets: Dict[str, List[Prim]] = {
        "site_layout": site_primitives(p),
        "ground_floor_plan": floor_generator.plan_primitives(ground, "GROUND FLOOR PLAN"),
        "typical_floor_plan": floor_generator.plan_primitives(typical, f"TYPICAL FLOOR PLAN (1F - {p.floors - 1}F)"),
    }
    for f in ("S", "N", "W", "E"):
        key = {"S": "front", "N": "rear", "W": "left", "E": "right"}[f]
        sheets[f"{key}_elevation"] = elevation_primitives(p, ground, typical, f)
    sheets["section_AA"] = section_primitives(p, ground, typical)
    return sheets


def pack_sheets(sheets: Dict[str, List[Prim]], gap: float = 9000.0, max_width: float = 150000.0):
    """Shelf-pack all sheets into one model space.  Returns {name: (shifted_prims, bbox)}."""
    placed = {}
    x = y = row_h = 0.0
    for name, prims in sheets.items():
        x0, y0, x1, y1 = bbox_of(prims)
        w, h = x1 - x0, y1 - y0
        if x > 0 and x + w > max_width:
            y -= row_h + gap
            x, row_h = 0.0, 0.0
        dx, dy = x - x0, y - y1          # top-left of the bbox at (x, y)
        sp = shift(prims, dx, dy)
        placed[name] = (sp, (x, y - h, x + w, y))
        x += w + gap
        row_h = max(row_h, h)
    return placed


# ==========================================================================
# DXF emission
# ==========================================================================
def new_document(version: Optional[str] = None):
    doc = ezdxf.new(dxfversion=version or settings.DXF_VERSION, setup=True)
    doc.units = units.MM
    doc.header["$INSUNITS"] = 4
    doc.header["$LTSCALE"] = 100
    for name, st in LAYERS.items():
        doc.layers.add(name, color=st["aci"], linetype=LINETYPE.get(st["ls"], "CONTINUOUS"))
    return doc


def emit(msp, prims: List[Prim]) -> None:
    for pr in prims:
        at = {"layer": pr.layer}
        aci = LAYERS.get(pr.layer, {}).get("aci", 7)
        if pr.kind == "line":
            msp.add_line(pr.pts[0], pr.pts[1], dxfattribs=at)
        elif pr.kind in ("poly", "rect"):
            if pr.kind == "rect":
                (x0, y0), (x1, y1) = pr.pts
                pts, closed = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True
            else:
                pts, closed = pr.pts, pr.closed
            msp.add_lwpolyline(pts, close=closed, dxfattribs=at)
            if pr.fill and len(pts) >= 3:
                h = msp.add_hatch(dxfattribs=at)
                h.set_solid_fill(color=aci)
                h.paths.add_polyline_path(pts, is_closed=True)
        elif pr.kind == "circle":
            msp.add_circle(pr.pts[0], pr.radius, dxfattribs=at)
        elif pr.kind == "arc":
            msp.add_arc(pr.pts[0], pr.radius, pr.a0, pr.a1, dxfattribs=at)
        elif pr.kind == "text":
            t = msp.add_text(pr.text, height=pr.height, dxfattribs={**at, "rotation": pr.rotation})
            t.set_placement(pr.pts[0], align=ALIGN.get(pr.align, TextEntityAlignment.MIDDLE_CENTER))
        elif pr.kind == "dim":
            (x0, y0), (x1, y1) = pr.pts
            base = (x0, y0 + pr.offset) if pr.angle == 0 else (x0 + pr.offset, y0)
            h = pr.height or 250
            d = msp.add_linear_dim(
                base=base, p1=(x0, y0), p2=(x1, y1), angle=pr.angle, dimstyle="EZDXF",
                override={"dimtxt": h, "dimasz": h * 0.8, "dimexe": 100, "dimexo": 100, "dimgap": 60,
                          "dimtad": 1, "dimdec": 0},
                dxfattribs=at)
            d.render()


def write_dxf(path: Path, sheets: Dict[str, List[Prim]], version: Optional[str] = None) -> Path:
    doc = new_document(version)
    emit(doc.modelspace(), [pr for prims in sheets.values() for pr in prims])
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
    return path


def generate_dxf_files(p: BuildingParams, out_dir: Path, ground: Optional[Layout] = None,
                       typical: Optional[Layout] = None,
                       progress: Optional[Callable[[int, str], None]] = None) -> Dict[str, Path]:
    """Writes building.dxf (all sheets) plus one DXF per sheet.  Returns {label: path}."""
    ground = ground or build_layout(p, "ground")
    typical = typical or build_layout(p, "typical")
    out_dir.mkdir(parents=True, exist_ok=True)
    say = progress or (lambda pct, msg: None)
    say(5, "Building sheet geometry")
    sheets = build_sheets(p, ground, typical)
    files: Dict[str, Path] = {}

    say(25, "Writing combined building.dxf")
    packed = pack_sheets(sheets)
    files["building"] = write_dxf(out_dir / "building.dxf", {k: v[0] for k, v in packed.items()})
    say(55, "Writing AutoCAD 2010 compatible DXF")
    files["building_R2010"] = write_dxf(out_dir / "building_R2010.dxf", {k: v[0] for k, v in packed.items()}, "R2010")

    sheet_dir = out_dir / "sheets"
    n = len(sheets)
    for i, (name, prims) in enumerate(sheets.items(), 1):
        say(55 + int(40 * i / n), f"Writing sheet {name}.dxf")
        files[name] = write_dxf(sheet_dir / f"{name}.dxf", {name: prims})
    return files
