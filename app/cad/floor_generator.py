"""Assembles a complete floor plan (primitives) from a ``Layout``."""
from __future__ import annotations

from typing import List

from ..measurements import Layout, Prim, rect
from . import lift_generator, room_generator, staircase_generator, wall_generator


def plan_primitives(layout: Layout, title: str, with_dims: bool = True) -> List[Prim]:
    p = layout.params
    prims: List[Prim] = []
    prims += room_generator.furniture_prims(layout)
    prims += wall_generator.beam_prims(layout)
    prims += wall_generator.wall_prims(layout)
    prims += wall_generator.column_prims(layout)
    prims += wall_generator.opening_prims(layout)
    prims += wall_generator.schedule_tags(layout)
    if layout.stair:
        prims += staircase_generator.stair_prims(layout.stair, p.floor_height)
    if layout.lift:
        prims += lift_generator.lift_prims(layout.lift)
    prims += room_generator.balcony_prims(layout)
    prims += room_generator.room_label_prims(layout)
    prims += room_generator.grid_prims(layout)
    if with_dims:
        prims += room_generator.dimension_prims(layout)
    prims += room_generator.north_arrow(p.length + 2600, p.breadth - 1200)
    prims += room_generator.title_block(p.length / 2, -(p.balcony_depth + 5800), title,
                                        f"{p.length / 1000:.1f} m x {p.breadth / 1000:.1f} m")
    return prims
