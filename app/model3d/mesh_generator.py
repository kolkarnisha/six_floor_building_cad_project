"""Low level mesh container: flat-shaded boxes / cylinders grouped by material, exported with trimesh.

All input coordinates are millimetres (CAD units); output meshes are in metres, Z up.
Optional Open3D / meshio helpers are used only when installed.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import trimesh
from loguru import logger

SCALE = 0.001
_BOX_FACES = [  # 6 faces: (normal, 4 corner index selectors into (x0|x1, y0|y1, z0|z1))
    ((0, 0, -1), [(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)]),
    ((0, 0, 1), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
    ((0, -1, 0), [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]),
    ((0, 1, 0), [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)]),
    ((-1, 0, 0), [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)]),
    ((1, 0, 0), [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]),
]


class MeshBuilder:
    def __init__(self) -> None:
        self._v: Dict[str, List[np.ndarray]] = {}
        self._f: Dict[str, List[np.ndarray]] = {}
        self._c: Dict[str, List[np.ndarray]] = {}
        self._n: Dict[str, int] = {}

    # ---- adding geometry ---------------------------------------------------------
    def _push(self, group: str, verts: np.ndarray, faces: np.ndarray, color) -> None:
        off = self._n.get(group, 0)
        self._v.setdefault(group, []).append(verts)
        self._f.setdefault(group, []).append(faces + off)
        col = np.tile(np.array(color, dtype=np.uint8), (len(verts), 1))
        self._c.setdefault(group, []).append(col)
        self._n[group] = off + len(verts)

    def add_box(self, x0, y0, z0, x1, y1, z1, color, group="walls") -> None:
        if x1 - x0 < 1e-6 or y1 - y0 < 1e-6 or z1 - z0 < 1e-6:
            return
        xs, ys, zs = (x0, x1), (y0, y1), (z0, z1)
        verts, faces = [], []
        for _, corners in _BOX_FACES:
            base = len(verts)
            for a, b, c in corners:
                verts.append((xs[a], ys[b], zs[c]))
            faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
        v = np.array(verts, dtype=float) * SCALE
        self._push(group, v, np.array(faces, dtype=np.int64), color)

    def add_rect_prism(self, rect, z0, z1, color, group="walls") -> None:
        self.add_box(rect[0], rect[1], z0, rect[2], rect[3], z1, color, group)

    def add_cylinder(self, cx, cy, r, z0, z1, color, group="roof", sections=24) -> None:
        m = trimesh.creation.cylinder(radius=r * SCALE, height=(z1 - z0) * SCALE, sections=sections)
        m.apply_translation([cx * SCALE, cy * SCALE, (z0 + z1) / 2 * SCALE])
        self._push(group, np.asarray(m.vertices), np.asarray(m.faces), color)

    def add_sphere(self, cx, cy, cz, r, color, group="landscape") -> None:
        m = trimesh.creation.icosphere(subdivisions=1, radius=r * SCALE)
        m.apply_translation([cx * SCALE, cy * SCALE, cz * SCALE])
        self._push(group, np.asarray(m.vertices), np.asarray(m.faces), color)

    # ---- output ---------------------------------------------------------------------
    @property
    def groups(self) -> List[str]:
        return list(self._v)

    def group_mesh(self, group: str) -> trimesh.Trimesh:
        v = np.vstack(self._v[group])
        f = np.vstack(self._f[group])
        c = np.vstack(self._c[group])
        return trimesh.Trimesh(vertices=v, faces=f, vertex_colors=c, process=False)

    def to_scene(self, y_up: bool = False) -> trimesh.Scene:
        scene = trimesh.Scene()
        for g in self.groups:
            m = self.group_mesh(g)
            if g == "glass":
                from trimesh.visual.material import PBRMaterial
                rgba = np.array(self._c[g][0][0], dtype=float) / 255.0
                m = trimesh.Trimesh(vertices=m.vertices, faces=m.faces, process=False)
                m.visual = trimesh.visual.TextureVisuals(
                    material=PBRMaterial(baseColorFactor=rgba.tolist(), alphaMode="BLEND",
                                         metallicFactor=0.2, roughnessFactor=0.1, name="glass"))
            scene.add_geometry(m, node_name=g, geom_name=g)
        if y_up:  # glTF convention: +Y is up
            scene.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
        return scene

    def to_mesh(self) -> trimesh.Trimesh:
        return trimesh.util.concatenate([self.group_mesh(g) for g in self.groups])

    def stats(self) -> dict:
        m = self.to_mesh()
        b = m.bounds
        return {
            "groups": {g: int(sum(len(x) for x in self._f[g])) for g in self.groups},
            "vertices": int(len(m.vertices)), "triangles": int(len(m.faces)),
            "bounds_min_m": [round(float(x), 3) for x in b[0]],
            "bounds_max_m": [round(float(x), 3) for x in b[1]],
            "size_m": [round(float(x), 3) for x in (b[1] - b[0])],
        }


def export_mesh_files(builder: MeshBuilder, out_dir: Path, stem: str = "building") -> Dict[str, Path]:
    """Writes building.obj / .stl / .glb (metres).  OBJ + STL stay Z-up (CAD), GLB is Y-up (glTF)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files: Dict[str, Path] = {}
    mesh = builder.to_mesh()
    files["obj"] = out_dir / f"{stem}.obj"
    mesh.export(files["obj"])
    files["stl"] = out_dir / f"{stem}.stl"
    mesh.export(files["stl"])
    files["glb"] = out_dir / f"{stem}.glb"
    builder.to_scene(y_up=True).export(files["glb"])
    return files


def optional_open3d_check(obj_path: Path) -> dict:
    """If Open3D is installed, load the OBJ and report mesh health. Returns {} otherwise."""
    try:
        import open3d as o3d  # type: ignore
        m = o3d.io.read_triangle_mesh(str(obj_path))
        return {"open3d_vertices": len(m.vertices), "open3d_triangles": len(m.triangles),
                "open3d_watertight": bool(m.is_watertight())}
    except Exception as exc:
        logger.debug("open3d check skipped: {}", exc)
        return {}
