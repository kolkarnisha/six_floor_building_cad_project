"""Room labels, furniture symbols, balconies, grid, dimensions and title blocks."""
from __future__ import annotations

from typing import List

from ..measurements import (Layout, Prim, circle, dim, line, poly, rect, text)


def room_label_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    for r in layout.rooms:
        if r.type in ("stair", "lift", "duct"):
            if r.type == "duct":
                cx, cy = r.center
                out.append(text("ROOM-TEXT", (cx, cy), "DUCT", 150))
            continue
        cx, cy = r.center
        h = 250 if r.w > 3000 and r.h > 2500 else 180
        out.append(text("ROOM-TEXT", (cx, cy + h * 0.9), r.name, h))
        out.append(text("ROOM-TEXT", (cx, cy - h * 0.9), f"{r.w / 1000:.2f} x {r.h / 1000:.2f}", h * 0.75))
        out.append(text("ROOM-TEXT", (cx, cy - h * 2.1), f"{r.area_m2:.1f} m\u00b2", h * 0.75))
    return out


def furniture_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    for r in layout.rooms:
        x0, y0, x1, y1 = r.rect
        cx, cy = r.center
        if r.type in ("master", "bedroom") and r.w > 2800 and r.h > 3200:
            # bed against the wall that is furthest from the corridor
            by = y0 + 450 if cy < layout.bounds[1] + (layout.bounds[3] - layout.bounds[1]) / 2 else y1 - 450 - 2000
            out.append(rect("FURNITURE", cx - 900, by, cx + 900, by + 2000))
            out.append(rect("FURNITURE", cx - 800, by + 1500, cx - 100, by + 1900))
            out.append(rect("FURNITURE", cx + 100, by + 1500, cx + 800, by + 1900))
        elif r.type == "living" and r.w > 3500:
            out.append(rect("FURNITURE", cx - 1200, cy - 450, cx + 1200, cy + 450))
            out.append(rect("FURNITURE", cx - 500, cy - 1150, cx + 500, cy - 700))
        elif r.type == "dining" and r.w > 3000:
            out.append(rect("FURNITURE", cx - 900, cy - 450 - 450, cx + 900, cy + 450 - 450))
        elif r.type == "kitchen":
            out.append(rect("FURNITURE", x0 + 100, y0 + 100, x1 - 100, y0 + 700))
            out.append(circle("FURNITURE", (x0 + 600, y0 + 400), 140))
        elif r.type == "toilet" and r.w > 1500:
            out.append(rect("FURNITURE", x0 + 200, y0 + 200, x0 + 600, y0 + 750))
            out.append(circle("FURNITURE", (x1 - 450, y0 + 450), 210))
    return out


def balcony_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    for b in layout.balconies:
        x0, y0, x1, y1 = b.rect
        out.append(rect("BALCONY", x0, y0, x1, y1))
        d = 100
        if b.face == "S":
            out.append(line("BALCONY", (x0 + d, y0 + d), (x1 - d, y0 + d)))
        else:
            out.append(line("BALCONY", (x0 + d, y1 - d), (x1 - d, y1 - d)))
        out.append(text("BALCONY", ((x0 + x1) / 2, (y0 + y1) / 2), "BALCONY", 180))
    return out


def grid_prims(layout: Layout) -> List[Prim]:
    out: List[Prim] = []
    L, B = layout.params.length, layout.params.breadth
    top = B + layout.params.balcony_depth + 1100
    for i, x in enumerate(layout.grid_x, 1):
        out.append(line("GRID", (x, -layout.params.balcony_depth - 400), (x, top)))
        out.append(circle("GRID", (x, top + 450), 450))
        out.append(text("GRID", (x, top + 450), str(i), 300))
    left = -layout.params.balcony_depth - 3600
    for j, y in enumerate(layout.grid_y):
        lab = chr(ord("A") + j)
        out.append(line("GRID", (left + 900, y), (L + 500, y)))
        out.append(circle("GRID", (left + 450, y), 450))
        out.append(text("GRID", (left + 450, y), lab, 300))
    return out


def dimension_prims(layout: Layout) -> List[Prim]:
    p = layout.params
    L, B = p.length, p.breadth
    bd = p.balcony_depth
    out: List[Prim] = []
    # bottom chains
    xs = [0.0] + [x for x in layout.grid_x[1:-1]] + [L]
    for a, b in zip(xs[:-1], xs[1:]):
        out.append(dim((a, 0), (b, 0), -(bd + 1300)))
    out.append(dim((0, 0), (L, 0), -(bd + 2700)))
    ys = [0.0] + [y for y in layout.grid_y[1:-1]] + [B]
    for a, b in zip(ys[:-1], ys[1:]):
        out.append(dim((0, a), (0, b), -(bd + 1300), angle=90))
    out.append(dim((0, 0), (0, B), -(bd + 2700), angle=90))
    # entrance / stair / lift callouts
    return out


def north_arrow(x: float, y: float, r: float = 800) -> List[Prim]:
    return [circle("TITLE", (x, y), r),
            poly("TITLE", [(x, y + r * 1.5), (x - r * 0.45, y - r * 0.6), (x, y - r * 0.2), (x + r * 0.45, y - r * 0.6)],
                 closed=True, fill=True),
            text("TITLE", (x, y + r * 2.1), "N", 380)]


def title_block(x: float, y: float, title: str, sub: str = "", scale: str = "1:100") -> List[Prim]:
    out = [text("TITLE", (x, y), title, 600),
           line("TITLE", (x - len(title) * 190, y - 520), (x + len(title) * 190, y - 520)),
           text("TITLE", (x, y - 950), f"SCALE {scale}   |   ALL DIMENSIONS IN MM" + (f"   |   {sub}" if sub else ""), 250)]
    return out
