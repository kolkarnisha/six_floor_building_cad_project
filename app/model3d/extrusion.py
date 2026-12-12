"""Extrusion helpers: axis aligned rectangles, wall segments and arbitrary shapely polygons."""
from __future__ import annotations

from typing import Iterable, Tuple

import numpy as np
import trimesh
from shapely.geometry import Polygon

from ..measurements import Wall, wall_rect
from .mesh_generator import SCALE, MeshBuilder


def extrude_rect(mb: MeshBuilder, rect, z0: float, z1: float, color, group: str = "walls") -> None:
    mb.add_box(rect[0], rect[1], z0, rect[2], rect[3], z1, color, group)


def extrude_wall(mb: MeshBuilder, w: Wall, z0: float, z1: float, color, group: str = "walls") -> None:
    extrude_rect(mb, wall_rect(w), z0, z1, color, group)


def extrude_polygon(mb: MeshBuilder, pts: Iterable[Tuple[float, float]], z0: float, z1: float, color,
                    group: str = "walls") -> None:
    """Extrude any simple polygon (mm).  Uses trimesh/mapbox-earcut for triangulation."""
    poly = Polygon(list(pts))
    if not poly.is_valid or poly.area <= 0:
        poly = poly.buffer(0)
    m = trimesh.creation.extrude_polygon(poly, (z1 - z0))
    verts = np.asarray(m.vertices).copy()
    verts[:, 2] += z0
    mb._push(group, verts * SCALE, np.asarray(m.faces), color)
