"""Floor-plan image -> CAD entities (OpenCV + NumPy).

Pipeline: auto-crop -> binarise -> keep thick ink (walls) -> long horizontal / vertical runs ->
merge into wall centre-lines -> gaps in walls become doors / windows -> free-space components
become rooms -> everything is scaled to the building length x breadth in millimetres.

This is a heuristic, best-effort detector: it works on clean orthogonal drawings (like CAD
plot images). Hand drawn / photographed plans need manual correction in the generated DXF.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..measurements import Layout, Opening, Room, Wall, build_layout
from ..variables import BuildingParams
from .room_detection import DetectedRoom, detect_rooms, name_rooms


@dataclass
class DetectedPlan:
    image_size_px: Tuple[int, int]
    scale_mm_per_px: Tuple[float, float]
    walls: List[dict] = field(default_factory=list)      # orient, c, a, b, t, exterior (mm)
    rooms: List[dict] = field(default_factory=list)      # name, rect (mm), area_m2
    openings: List[dict] = field(default_factory=list)   # kind, orient, c, lo, hi (mm)
    warnings: List[str] = field(default_factory=list)
    origin_px: Tuple[float, float] = (0.0, 0.0)          # image position of the plan's top-left corner
    breadth_mm: float = 0.0

    def summary(self) -> dict:
        return {
            "image_size_px": list(self.image_size_px),
            "scale_mm_per_px": [round(s, 2) for s in self.scale_mm_per_px],
            "walls": len(self.walls), "rooms": len(self.rooms),
            "doors": sum(1 for o in self.openings if o["kind"] == "door"),
            "windows": sum(1 for o in self.openings if o["kind"] == "window"),
            "warnings": self.warnings,
        }


# ---------------------------------------------------------------------------
def load_image(path: Path) -> np.ndarray:
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read the image file")
    return img


def auto_crop(img: np.ndarray) -> np.ndarray:
    """Crops screenshots / scans to the drawing: first to the large bright 'paper' area (removes dark
    phone bars and UI), then removes any remaining uniform border."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    bright = g > 200
    rows = np.where(bright.mean(axis=1) > 0.6)[0]
    cols = np.where(bright.mean(axis=0) > 0.3)[0]
    if len(rows) > 0.2 * h and 0 < h - len(rows) and (rows[-1] - rows[0]) > 0.2 * h:
        r0, r1 = rows[0], rows[-1] + 1
        g, img = g[r0:r1], img[r0:r1]
    rows = np.where(g.std(axis=1) > 6)[0]
    cols = np.where(g.std(axis=0) > 6)[0]
    if len(rows) < 10 or len(cols) < 10:
        return img
    return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def _binarise(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    # drawings come as dark lines on light paper; also handle light lines on dark paper
    if g.mean() < 110:
        g = 255 - g
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return bw


def extract_wall_mask(bw: np.ndarray) -> Tuple[np.ndarray, int]:
    """Keeps only thick, long, axis-aligned strokes."""
    h, w = bw.shape
    # estimate the wall stroke thickness with a distance transform
    dist = cv2.distanceTransform(bw, cv2.DIST_L2, 3)
    strong = dist[dist > 1.5]
    thick = int(round(2 * np.percentile(strong, 35))) if strong.size else 3
    thick = int(np.clip(thick, 3, 25))
    k = max(3, thick - 2)
    thick_ink = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    run = max(14, int(0.05 * max(h, w)))
    horiz = cv2.morphologyEx(thick_ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (run, 1)))
    vert = cv2.morphologyEx(thick_ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, run)))
    mask = cv2.bitwise_or(horiz, vert)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    return mask, thick


def _segments(mask: np.ndarray, orient: str, thick: int) -> List[Tuple[float, float, float, float]]:
    """(c, a, b, t) in px for every straight stroke of the given orientation."""
    n = max(14, int(0.05 * max(mask.shape)))
    k = (n, 1) if orient == "h" else (1, n)
    m = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if orient == "h" and w >= 2 * h:
            out.append((y + h / 2, x, x + w, h))
        elif orient == "v" and h >= 2 * w:
            out.append((x + w / 2, y, y + h, w))
    return out


def _merge_collinear(segs, tol: float, gap_join: float):
    """Group by centre-line, join pieces that touch / overlap (gap <= gap_join)."""
    segs = sorted(segs)
    lines: List[List[tuple]] = []
    for s in segs:
        if lines and abs(lines[-1][0][0] - s[0]) <= tol:
            lines[-1].append(s)
        else:
            lines.append([s])
    merged = []
    for grp in lines:
        c = float(np.mean([g[0] for g in grp]))
        t = float(np.max([g[3] for g in grp]))
        grp = sorted(grp, key=lambda g: g[1])
        cur_a, cur_b = grp[0][1], grp[0][2]
        pieces = []
        for g in grp[1:]:
            if g[1] - cur_b <= gap_join:
                cur_b = max(cur_b, g[2])
            else:
                pieces.append((cur_a, cur_b))
                cur_a, cur_b = g[1], g[2]
        pieces.append((cur_a, cur_b))
        merged.append((c, t, pieces))
    return merged


def process_plan_image(path: Path, params: BuildingParams, plan_type: str = "floor_plan") -> Tuple[DetectedPlan, np.ndarray]:
    img = auto_crop(load_image(path))
    # cap working resolution
    scale = 1600 / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    bw = _binarise(img)
    wall_mask, thick = extract_wall_mask(bw)
    H, W = wall_mask.shape
    plan = DetectedPlan((W, H), (1.0, 1.0))

    hs = _segments(wall_mask, "h", thick)
    vs = _segments(wall_mask, "v", thick)
    if len(hs) < 2 or len(vs) < 2:
        plan.warnings.append("Few straight wall strokes were found; is this a clear floor plan?")
        return plan, img

    # keep only strokes inside the envelope of the long (structural) walls: drops dimension lines / titles
    lens = [s[2] - s[1] for s in hs + vs]
    core = [s for s in hs + vs if (s[2] - s[1]) >= 0.4 * max(lens)]
    cx0 = min(s[1] if s in hs else s[0] for s in core)
    cx1 = max(s[2] if s in hs else s[0] for s in core)
    cy0 = min(s[0] if s in hs else s[1] for s in core)
    cy1 = max(s[0] if s in hs else s[2] for s in core)
    m = thick * 4
    hs = [s for s in hs if cy0 - m <= s[0] <= cy1 + m and s[2] >= cx0 - m and s[1] <= cx1 + m]
    vs = [s for s in vs if cx0 - m <= s[0] <= cx1 + m and s[2] >= cy0 - m and s[1] <= cy1 + m]
    ys = [s[0] for s in hs]
    xs = [s[0] for s in vs]
    ext_x0 = min(min(xs), min(s[1] for s in hs))
    ext_x1 = max(max(xs), max(s[2] for s in hs))
    ext_y0 = min(min(ys), min(s[1] for s in vs))
    ext_y1 = max(max(ys), max(s[2] for s in vs))
    bw_px, bh_px = ext_x1 - ext_x0, ext_y1 - ext_y0
    if bw_px < 50 or bh_px < 50:
        plan.warnings.append("Detected walls are too small to scale")
        return plan, img
    L, B = params.length, params.breadth
    sx, sy = L / bw_px, B / bh_px
    plan.scale_mm_per_px = (sx, sy)
    plan.origin_px = (float(ext_x0), float(ext_y0))
    plan.breadth_mm = float(B)
    asp_img, asp_in = bw_px / bh_px, L / B
    if abs(asp_img / asp_in - 1) > 0.15:
        plan.warnings.append(
            f"Plan aspect ratio {asp_img:.2f} differs from entered {asp_in:.2f}; it was stretched to fit the dimensions.")

    def X(px):   # image x -> mm
        return (px - ext_x0) * sx

    def Y(py):   # image y (down) -> mm (up)
        return B - (py - ext_y0) * sy

    tol = max(4.0, thick * 1.6)
    gap_join = max(3.0, thick * 0.8)
    door_min, door_max = 500 / sx, 2600 / sx
    walls: List[Wall] = []
    openings: List[Opening] = []
    ink = bw
    seal: List[Tuple[str, float, float, float]] = []   # (orient, c_px, a_px, b_px) drawn into the clean mask

    def add_orient(orient: str, segs):
        for c_px, t_px, pieces in _merge_collinear(segs, tol, gap_join):
            c_mm = Y(c_px) if orient == "h" else X(c_px)
            is_ext_line = (abs(c_px - (ext_y0 if orient == "h" else ext_x0)) < tol * 2 or
                           abs(c_px - (ext_y1 if orient == "h" else ext_x1)) < tol * 2)
            t_mm = params.outer_wall if is_ext_line else params.inner_wall
            for a, b in pieces:
                if (b - a) < 3 * thick:
                    continue
                seal.append((orient, c_px, a, b))
                if orient == "h":
                    a_mm, b_mm = X(a), X(b)
                else:
                    a_mm, b_mm = Y(b), Y(a)
                walls.append(Wall(orient, c_mm, a_mm, b_mm, t_mm, is_ext_line))
            # gaps between consecutive pieces -> openings
            for (a0, b0), (a1, b1) in zip(pieces[:-1], pieces[1:]):
                gap = a1 - b0
                if gap <= 0.2 * max(H, W):            # seal every plausible opening so rooms close up
                    seal.append((orient, c_px, b0, a1))
                if not (door_min <= gap <= door_max):
                    continue
                if orient == "h":
                    strip = ink[int(max(0, c_px - thick * 1.2)):int(c_px + thick * 1.2) + 1, int(b0):int(a1)]
                else:
                    strip = ink[int(b0):int(a1), int(max(0, c_px - thick * 1.2)):int(c_px + thick * 1.2) + 1]
                density = float(strip.mean() / 255.0) if strip.size else 0.0
                kind = "window" if (is_ext_line and density > 0.05) else "door"
                if orient == "h":
                    lo, hi = X(b0), X(a1)
                else:
                    lo, hi = Y(a1), Y(b0)
                face = None
                if is_ext_line:
                    if orient == "h":
                        face = "N" if c_px < (ext_y0 + ext_y1) / 2 else "S"
                    else:
                        face = "W" if c_px < (ext_x0 + ext_x1) / 2 else "E"
                openings.append(Opening("window" if kind == "window" else "door", orient, c_mm, lo, hi,
                                        900 if kind == "window" else 0, 2100, face, 1, False, "detected",
                                        f"{'W' if kind == 'window' else 'D'}{len(openings) + 1}"))

    add_orient("h", hs)
    add_orient("v", vs)

    clean = np.zeros_like(wall_mask)
    for orient, c_px, a, b in seal:
        if orient == "h":
            cv2.line(clean, (int(a), int(c_px)), (int(b), int(c_px)), 255, max(3, thick))
        else:
            cv2.line(clean, (int(c_px), int(a)), (int(c_px), int(b)), 255, max(3, thick))
    # short wall stubs / thick ink inside the plan envelope also help to close rooms
    env = np.zeros_like(clean)
    cv2.rectangle(env, (int(cx0 - m), int(cy0 - m)), (int(cx1 + m), int(cy1 + m)), 255, -1)
    thick_inside = cv2.bitwise_and(cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(3, thick - 1), max(3, thick - 1)))), env)
    rooms_px = detect_rooms(cv2.bitwise_or(clean, thick_inside), gap_px=7)
    name_rooms(rooms_px, sx, sy)
    rooms = []
    for r in rooms_px:
        x0, y0, x1, y1 = r.rect_px
        rect = (max(0.0, X(x0)), max(0.0, Y(y1)), min(L, X(x1)), min(B, Y(y0)))
        if rect[2] - rect[0] < 800 or rect[3] - rect[1] < 800:
            continue
        rooms.append({"name": r.name, "rect": [round(v, 1) for v in rect],
                      "area_m2": round((rect[2] - rect[0]) * (rect[3] - rect[1]) / 1e6, 2)})
    total_area = L * B / 1e6
    kept = [r for r in rooms if r["area_m2"] < 0.6 * total_area]
    if len(kept) < len(rooms):
        plan.warnings.append("Room segmentation was inconclusive for open-plan areas (a region covering most of the "
                             "plan was discarded). Walls, doors and windows are still converted.")
    rooms = kept
    plan.walls = [asdict(w) for w in walls]
    plan.openings = [asdict(o) for o in openings]
    plan.rooms = rooms
    if not rooms:
        plan.warnings.append("No closed rooms were found; room labels will be missing in the CAD output.")
    return plan, img


def draw_overlay(img: np.ndarray, plan: DetectedPlan, out: Path) -> Path:
    """Annotated PNG: walls red, rooms green, doors orange, windows blue."""
    vis = img.copy()
    sx, sy = plan.scale_mm_per_px
    ox, oy = plan.origin_px

    def px(x_mm: float, y_mm: float) -> Tuple[int, int]:
        return int(round(x_mm / sx + ox)), int(round((plan.breadth_mm - y_mm) / sy + oy))

    for r in plan.rooms:
        x0, y0, x1, y1 = r["rect"]
        p0, p1 = px(x0, y1), px(x1, y0)
        cv2.rectangle(vis, p0, p1, (60, 170, 60), 2)
        cv2.putText(vis, r["name"], (p0[0] + 6, p0[1] + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 120, 30), 1, cv2.LINE_AA)
    for w in plan.walls:
        if w["orient"] == "h":
            a, b = px(w["a"], w["c"]), px(w["b"], w["c"])
        else:
            a, b = px(w["c"], w["a"]), px(w["c"], w["b"])
        cv2.line(vis, a, b, (40, 40, 220), 3)
    for o in plan.openings:
        col = (230, 120, 20) if o["kind"] == "window" else (20, 140, 240)
        if o["orient"] == "h":
            a, b = px(o["lo"], o["c"]), px(o["hi"], o["c"])
        else:
            a, b = px(o["c"], o["lo"]), px(o["c"], o["hi"])
        cv2.line(vis, a, b, col, 5)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), vis)
    return out


# ---------------------------------------------------------------------------
def save_plan_json(plan: DetectedPlan, path: Path) -> Path:
    path.write_text(json.dumps(asdict(plan), indent=2), encoding="utf-8")
    return path


def layout_from_detection(params: BuildingParams, plan: DetectedPlan, floor_type: str = "typical") -> Optional[Layout]:
    """Converts detected geometry into a ``Layout`` that the DXF / 3D generators can draw.
    Returns None when too little was detected."""
    if len(plan.walls) < 4:
        return None
    walls = [Wall(**w) for w in plan.walls]
    openings = [Opening(**o) for o in plan.openings]
    rooms = [Room(r["name"], r["name"].lower(), tuple(r["rect"]), key=f"det{i}") for i, r in enumerate(plan.rooms)]
    L, B = params.length, params.breadth
    ref = build_layout(params, floor_type)
    return Layout(params, floor_type, rooms, walls, openings, [], ref.columns, ref.grid_x, ref.grid_y,
                  (params.outer_wall / 2, params.outer_wall / 2, L - params.outer_wall / 2, B - params.outer_wall / 2),
                  stair=None, lift=None, source="detected")
