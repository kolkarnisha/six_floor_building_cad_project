"""Static constants: building parameters, DXF layer table, 3D material colours."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields


@dataclass
class BuildingParams:
    """All dimensions are in millimetres."""

    project_name: str = "Six Floor Residential Building"
    length: float = 30000.0          # X direction
    breadth: float = 18000.0         # Y direction
    floors: int = 6                  # Ground + 5
    floor_height: float = 3050.0
    roof_height: float = 1000.0      # parapet above the roof slab
    outer_wall: float = 230.0
    inner_wall: float = 115.0
    entrance_width: float = 2000.0
    stair_width: float = 3000.0
    stair_depth: float = 5000.0
    lift_width: float = 2000.0
    lift_depth: float = 2000.0
    corridor_width: float = 3000.0
    slab_thickness: float = 200.0
    balcony_depth: float = 1500.0
    column_size: float = 300.0
    headroom_height: float = 2400.0  # stair / lift overrun above the roof slab
    # site
    setback_front: float = 10000.0   # south side, entrance + parking
    setback_rear: float = 3000.0
    setback_side: float = 3000.0
    parking_bays: int = 6

    # ---- derived -------------------------------------------------------
    @property
    def total_height(self) -> float:
        """Ground level to roof slab: 6 x 3050 = 18 300 mm."""
        return self.floors * self.floor_height

    @property
    def overall_height(self) -> float:
        """Including the parapet."""
        return self.total_height + self.roof_height

    # ---- helpers -------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "BuildingParams":
        data = data or {}
        names = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in names and v is not None}
        return cls(**clean)

    def validate(self) -> "BuildingParams":
        errs: list[str] = []
        o = self.outer_wall / 2
        if not 2 <= self.floors <= 12:
            errs.append("floors must be between 2 and 12")
        if not 2700 <= self.floor_height <= 4500:
            errs.append("floor_height must be between 2700 and 4500 mm")
        if not 1000 <= self.corridor_width <= 4000:
            errs.append("corridor_width must be between 1000 and 4000 mm")
        if self.inner_wall <= 0 or self.outer_wall < self.inner_wall:
            errs.append("outer_wall must be >= inner_wall > 0")
        if self.length < 22000:
            errs.append("length must be at least 22000 mm for the generated layout")
        if self.breadth < 14000:
            errs.append("breadth must be at least 14000 mm for the generated layout")
        ds = (self.breadth - 2 * o - self.corridor_width) / 2
        if ds < 5000:
            errs.append("breadth too small: apartment depth would be under 5000 mm")
        if ds < self.stair_depth + 1500:
            errs.append("stair_depth does not fit in the north apartment row")
        if self.entrance_width < 900 or self.entrance_width > 4000:
            errs.append("entrance_width must be between 900 and 4000 mm")
        core_w = self.stair_width + self.lift_width
        side_w = (self.length - 2 * o - core_w) / 2
        lobby_w = max(6000.0, self.entrance_width + 3000)
        side_s = (self.length - 2 * o - lobby_w) / 2
        if min(side_w, side_s) < 6000:
            errs.append("length too small for the stair + lift core / lobby")
        if errs:
            raise ValueError("; ".join(errs))
        return self


# --------------------------------------------------------------------------
# DXF layers.  aci = AutoCAD colour index, color = colour used in PNG renders.
# --------------------------------------------------------------------------
LAYERS: dict[str, dict] = {
    "WALL-OUTER":  dict(aci=7,  color="#1b1f27", lw=1.4, ls="-"),
    "WALL-INNER":  dict(aci=8,  color="#4a5160", lw=1.0, ls="-"),
    "DOORS":       dict(aci=3,  color="#1f8a4c", lw=0.9, ls="-"),
    "WINDOWS":     dict(aci=4,  color="#1a8fb5", lw=0.9, ls="-"),
    "STAIRS":      dict(aci=6,  color="#8a3fa8", lw=0.8, ls="-"),
    "LIFT":        dict(aci=5,  color="#2250c8", lw=0.9, ls="-"),
    "COLUMNS":     dict(aci=1,  color="#c4281c", lw=0.8, ls="-"),
    "BEAMS":       dict(aci=30, color="#d9822b", lw=0.7, ls="--"),
    "GRID":        dict(aci=8,  color="#9aa3b2", lw=0.5, ls="-."),
    "BALCONY":     dict(aci=6,  color="#8a3fa8", lw=0.9, ls="-"),
    "FURNITURE":   dict(aci=9,  color="#9ca3af", lw=0.5, ls="-"),
    "ROOM-TEXT":   dict(aci=7,  color="#111827", lw=0.5, ls="-"),
    "TEXT":        dict(aci=2,  color="#b45309", lw=0.5, ls="-"),
    "DIMENSIONS":  dict(aci=3,  color="#0f7a3a", lw=0.6, ls="-"),
    "TITLE":       dict(aci=7,  color="#111827", lw=0.8, ls="-"),
    "SITE":        dict(aci=5,  color="#1d4ed8", lw=1.2, ls="-."),
    "SETBACK":     dict(aci=1,  color="#dc2626", lw=0.7, ls="--"),
    "PARKING":     dict(aci=8,  color="#6b7280", lw=0.7, ls="-"),
    "LANDSCAPE":   dict(aci=3,  color="#3f9a4d", lw=0.7, ls="-"),
    "ROAD":        dict(aci=252, color="#6b7280", lw=0.7, ls="-"),
    "ELEV-OUTLINE": dict(aci=7, color="#1b1f27", lw=1.3, ls="-"),
    "ELEV-GLASS":  dict(aci=4,  color="#8fcbe3", lw=0.7, ls="-"),
    "ELEV-FLOOR":  dict(aci=8,  color="#6b7280", lw=0.6, ls="--"),
    "ELEV-DETAIL": dict(aci=9,  color="#4b5563", lw=0.6, ls="-"),
    "GROUND":      dict(aci=7,  color="#111827", lw=1.6, ls="-"),
    "SECTION-CUT": dict(aci=7,  color="#1b1f27", lw=1.0, ls="-"),
    "FOUNDATION":  dict(aci=8,  color="#374151", lw=1.0, ls="-"),
    "ANNOTATION":  dict(aci=2,  color="#b45309", lw=0.6, ls="-"),
    "DETECTED":    dict(aci=1,  color="#d11d4a", lw=1.0, ls="-"),
}

# fill colours for filled primitives in PNG renders
FILL_COLORS: dict[str, str] = {
    "WALL-OUTER": "#1b1f27", "WALL-INNER": "#4a5160", "COLUMNS": "#c4281c",
    "SECTION-CUT": "#1b1f27", "FOUNDATION": "#374151", "ELEV-GLASS": "#bfe3f2",
    "LANDSCAPE": "#cfe8d0", "PARKING": "#e5e7eb", "ROAD": "#d1d5db", "LIFT": "#dbe5fb",
    "STAIRS": "#eadcf2", "BALCONY": "#efe3f6", "SITE": "#eef2ff", "FURNITURE": "#f3f4f6",
}

# 3D material colours (RGBA 0-255)
MATERIALS: dict[str, tuple] = {
    "wall_outer": (238, 234, 224, 255),
    "wall_accent": (186, 170, 150, 255),
    "wall_inner": (247, 245, 240, 255),
    "slab": (170, 170, 166, 255),
    "glass": (110, 168, 214, 120),
    "door": (112, 78, 52, 255),
    "column": (200, 196, 188, 255),
    "roof": (120, 124, 130, 255),
    "parapet": (226, 222, 214, 255),
    "coping": (140, 140, 140, 255),
    "ground": (120, 158, 100, 255),
    "road": (66, 68, 74, 255),
    "parking": (96, 98, 104, 255),
    "line": (240, 240, 240, 255),
    "path": (205, 194, 170, 255),
    "stair": (214, 208, 200, 255),
    "lift": (150, 160, 172, 255),
    "balcony": (205, 205, 200, 255),
    "railing": (150, 200, 225, 130),
    "handrail": (70, 74, 82, 255),
    "tank": (60, 80, 120, 255),
    "trunk": (96, 70, 48, 255),
    "leaf": (64, 128, 70, 255),
    "compound": (214, 208, 196, 255),
    "car1": (176, 36, 36, 255),
    "car2": (50, 80, 140, 255),
    "car3": (210, 210, 214, 255),
}
