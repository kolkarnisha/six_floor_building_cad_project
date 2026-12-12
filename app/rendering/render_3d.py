"""3D visualisation. PyVista (VTK, off-screen) when USE_PYVISTA=true, otherwise a matplotlib
painter's-algorithm renderer with flat shading and back-face culling (works on any server)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import trimesh  # noqa: E402
from loguru import logger  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

from ..config import settings  # noqa: E402

VIEWS = {
    "iso_southeast": dict(elev=24, azim=-52, title="3D VIEW - SOUTH EAST"),
    "iso_northwest": dict(elev=24, azim=128, title="3D VIEW - NORTH WEST"),
    "front_south": dict(elev=10, azim=-90, title="3D VIEW - FRONT"),
    "top": dict(elev=88, azim=-90, title="3D VIEW - TOP"),
}
LIGHT = np.array([0.45, -0.6, 0.65])
LIGHT /= np.linalg.norm(LIGHT)


def _render_matplotlib(mesh: trimesh.Trimesh, out: Path, elev: float, azim: float, title: str,
                       size=(13, 9), dpi=110) -> Path:
    # split big triangles so the painter's algorithm sorts roofs / ground correctly
    try:
        sv, sf, idx = trimesh.remesh.subdivide_to_size(mesh.vertices, mesh.faces, max_edge=2.2, return_index=True)
        base_cols = mesh.visual.vertex_colors[mesh.faces[:, 0]][idx]
        v, f = sv, sf
    except Exception:  # older trimesh without return_index
        v, f = mesh.vertices, mesh.faces
        base_cols = mesh.visual.vertex_colors[f[:, 0]]
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ln[ln == 0] = 1
    n = n / ln[:, None]
    # camera direction (matplotlib convention)
    ar, er = np.radians(azim), np.radians(elev)
    cam = np.array([np.cos(er) * np.cos(ar), np.cos(er) * np.sin(ar), np.sin(er)])
    visible = n @ cam > -0.02
    shade = np.clip(0.38 + 0.62 * np.clip(n @ LIGHT, 0, 1), 0, 1)
    cols = base_cols[:, :4].astype(float) / 255.0
    cols[:, :3] *= shade[:, None]
    alpha_mask = cols[:, 3] < 0.9
    cols[alpha_mask, 3] = 0.45
    tri, cols = tri[visible], cols[visible]

    fig = plt.figure(figsize=size, dpi=dpi, facecolor="#eef2f7")
    ax = fig.add_axes([0, 0, 1, 0.95], projection="3d", facecolor="#eef2f7")
    ax.computed_zorder = False           # honour our own layer order
    zmax = tri[:, :, 2].max(axis=1)
    tiers = ((zmax <= -0.025, 1),                       # lawn
             ((zmax > -0.025) & (zmax <= 0.001), 2),    # paving and bay lines
             (zmax > 0.001, 3))                         # building, walls, trees, cars
    for sel, zo in tiers:
        if sel.any():
            pc = Poly3DCollection(tri[sel], facecolors=cols[sel], edgecolors=cols[sel], linewidths=0.15)
            pc.set_zorder(zo)
            ax.add_collection3d(pc)
    b = mesh.bounds
    c = (b[0] + b[1]) / 2
    span = (b[1] - b[0]).max() / 2 * 0.78
    ax.set_xlim(c[0] - span, c[0] + span)
    ax.set_ylim(c[1] - span, c[1] + span)
    ax.set_zlim(max(b[0][2], 0) - 0.1, max(b[0][2], 0) - 0.1 + 2 * span)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    fig.suptitle(title, fontsize=13, y=0.985, color="#1b2638")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=dpi, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out


def _render_pyvista(mesh: trimesh.Trimesh, out: Path, elev: float, azim: float, title: str) -> Path:
    import pyvista as pv  # type: ignore

    pv.OFF_SCREEN = True
    poly = pv.wrap(mesh)
    pl = pv.Plotter(off_screen=True, window_size=(1400, 950))
    pl.set_background("#eef2f7")
    pl.add_mesh(poly, scalars=mesh.visual.vertex_colors[:, :3], rgb=True, smooth_shading=False)
    b = mesh.bounds
    c = (b[0] + b[1]) / 2
    d = float(np.linalg.norm(b[1] - b[0])) * 0.9
    ar, er = np.radians(azim), np.radians(elev)
    pl.camera_position = [(c[0] + d * np.cos(er) * np.cos(ar), c[1] + d * np.cos(er) * np.sin(ar), c[2] + d * np.sin(er)),
                          tuple(c), (0, 0, 1)]
    pl.add_text(title, font_size=11, color="#1b2638")
    out.parent.mkdir(parents=True, exist_ok=True)
    pl.screenshot(str(out))
    pl.close()
    return out


def render_view(mesh: trimesh.Trimesh, out: Path, view: str = "iso_southeast", use_pyvista: Optional[bool] = None) -> Path:
    cfg = VIEWS[view]
    use_pv = settings.USE_PYVISTA if use_pyvista is None else use_pyvista
    if use_pv:
        try:
            return _render_pyvista(mesh, out, cfg["elev"], cfg["azim"], cfg["title"])
        except Exception as exc:
            logger.warning("PyVista render failed ({}); using matplotlib", exc)
    return _render_matplotlib(mesh, out, cfg["elev"], cfg["azim"], cfg["title"])
