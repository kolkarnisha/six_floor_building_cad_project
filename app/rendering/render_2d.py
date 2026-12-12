"""PNG rendering of the 2D drawings (matplotlib) from the same primitives used for the DXF."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Arc, Circle, Polygon, Rectangle  # noqa: E402

from ..cad.dxf_generator import build_sheets, elevation_primitives, section_primitives, site_primitives  # noqa: E402
from ..cad import floor_generator  # noqa: E402
from ..measurements import Layout, Prim, bbox_of, build_layout  # noqa: E402
from ..variables import FILL_COLORS, LAYERS, BuildingParams  # noqa: E402

BG = "#ffffff"


def _style(layer: str) -> dict:
    return LAYERS.get(layer, dict(color="#222222", lw=0.8, ls="-"))


def paint(ax, prims: List[Prim], ppu: float) -> None:
    """Paint primitives on a matplotlib axis. ``ppu`` = points per drawing unit (for text size)."""
    for z, pr in enumerate(prims):
        st = _style(pr.layer)
        col, lw, ls = st["color"], st["lw"], st["ls"]
        fillc = FILL_COLORS.get(pr.layer, col)
        if pr.kind == "line":
            (x0, y0), (x1, y1) = pr.pts
            ax.plot([x0, x1], [y0, y1], color=col, lw=lw, ls=ls, solid_capstyle="butt")
        elif pr.kind == "rect":
            (x0, y0), (x1, y1) = pr.pts
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=pr.fill or pr.layer in ("PARKING-FILL",),
                                   facecolor=fillc if pr.fill else "none", edgecolor=col, lw=lw, ls=ls))
        elif pr.kind == "poly":
            ax.add_patch(Polygon(pr.pts, closed=pr.closed, fill=pr.fill, facecolor=fillc if pr.fill else "none",
                                 edgecolor=col, lw=lw, ls=ls))
        elif pr.kind == "circle":
            ax.add_patch(Circle(pr.pts[0], pr.radius, fill=False, edgecolor=col, lw=lw, ls=ls))
        elif pr.kind == "arc":
            a1 = pr.a1 if pr.a1 > pr.a0 else pr.a1 + 360
            ax.add_patch(Arc(pr.pts[0], 2 * pr.radius, 2 * pr.radius, theta1=pr.a0, theta2=a1, edgecolor=col, lw=lw))
        elif pr.kind == "text":
            ha = {"l": "left", "c": "center", "r": "right"}[pr.align[1]]
            va = {"t": "top", "m": "center", "b": "bottom"}[pr.align[0]]
            fs = max(2.5, pr.height * ppu * 0.95)
            ax.text(pr.pts[0][0], pr.pts[0][1], pr.text, fontsize=fs, ha=ha, va=va, color=col,
                    rotation=pr.rotation, family="DejaVu Sans", clip_on=False)
        elif pr.kind == "dim":
            (x0, y0), (x1, y1) = pr.pts
            dcol = _style("DIMENSIONS")["color"]
            if pr.angle == 0:
                yb = y0 + pr.offset
                sgn = 1 if pr.offset > 0 else -1
                ax.plot([x0, x0], [y0 + sgn * 100, yb + sgn * 120], color=dcol, lw=0.4)
                ax.plot([x1, x1], [y1 + sgn * 100, yb + sgn * 120], color=dcol, lw=0.4)
                ax.plot([x0, x1], [yb, yb], color=dcol, lw=0.6)
                for x in (x0, x1):
                    ax.plot([x - 90, x + 90], [yb - 90, yb + 90], color=dcol, lw=0.9)
                ax.text((x0 + x1) / 2, yb + sgn * 60, f"{abs(x1 - x0):.0f}", fontsize=max(2.5, (pr.height or 250) * ppu * 0.9),
                        ha="center", va="bottom" if sgn > 0 else "top", color=dcol)
            else:
                xb = x0 + pr.offset
                sgn = 1 if pr.offset > 0 else -1
                ax.plot([x0 + sgn * 100, xb + sgn * 120], [y0, y0], color=dcol, lw=0.4)
                ax.plot([x1 + sgn * 100, xb + sgn * 120], [y1, y1], color=dcol, lw=0.4)
                ax.plot([xb, xb], [y0, y1], color=dcol, lw=0.6)
                for y in (y0, y1):
                    ax.plot([xb - 90, xb + 90], [y - 90, y + 90], color=dcol, lw=0.9)
                ax.text(xb + sgn * 60, (y0 + y1) / 2, f"{abs(y1 - y0):.0f}", fontsize=max(2.5, (pr.height or 250) * ppu * 0.9),
                        ha="right" if sgn < 0 else "left", va="center", rotation=90, color=dcol)


def render_prims(prims: List[Prim], path: Path, width_in: float = 16.0, margin: float = 1500.0,
                 dpi: int = 110, title: Optional[str] = None) -> Path:
    x0, y0, x1, y1 = bbox_of(prims)
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    w, h = x1 - x0, y1 - y0
    height_in = max(3.0, min(width_in * h / w, 14.0))
    fig = plt.figure(figsize=(width_in, height_in), dpi=dpi, facecolor=BG)
    ax = fig.add_axes([0.005, 0.005, 0.99, 0.99])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.apply_aspect()
    bb = ax.get_window_extent()
    ppu = (bb.width / w) * 72.0 / fig.dpi
    paint(ax, prims, ppu)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, facecolor=BG)
    plt.close(fig)
    return path


# -------- convenience wrappers ------------------------------------------------
def render_plan(layout: Layout, path: Path, title: str) -> Path:
    return render_prims(floor_generator.plan_primitives(layout, title), path)


def render_site(p: BuildingParams, path: Path) -> Path:
    return render_prims(site_primitives(p), path)


def render_elevations(p: BuildingParams, ground: Layout, typical: Layout, out_dir: Path) -> Dict[str, Path]:
    files = {}
    for face, key in (("S", "front"), ("N", "rear"), ("W", "left"), ("E", "right")):
        files[f"{key}_elevation"] = render_prims(elevation_primitives(p, ground, typical, face),
                                                 out_dir / f"{key}_elevation.png", width_in=14)
    return files


def render_section(p: BuildingParams, ground: Layout, typical: Layout, path: Path) -> Path:
    return render_prims(section_primitives(p, ground, typical), path, width_in=12)


def render_all_2d(p: BuildingParams, ground: Layout, typical: Layout, out_dir: Path,
                  progress: Optional[Callable[[int, str], None]] = None,
                  include_elevations: bool = True) -> Dict[str, Path]:
    say = progress or (lambda pct, msg: None)
    out_dir.mkdir(parents=True, exist_ok=True)
    files: Dict[str, Path] = {}
    say(5, "Rendering site layout")
    files["site_layout"] = render_site(p, out_dir / "site_layout.png")
    say(30, "Rendering ground floor plan")
    files["ground_floor_plan"] = render_plan(ground, out_dir / "ground_floor_plan.png", "GROUND FLOOR PLAN")
    say(55, "Rendering typical floor plan")
    files["typical_floor_plan"] = render_plan(typical, out_dir / "typical_floor_plan.png",
                                              f"TYPICAL FLOOR PLAN (1F - {p.floors - 1}F)")
    if include_elevations:
        say(75, "Rendering elevations")
        files.update(render_elevations(p, ground, typical, out_dir))
        say(92, "Rendering section")
        files["section_AA"] = render_section(p, ground, typical, out_dir / "section_AA.png")
    return files
