"""Batch capture of the 3D views as PNG files."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Optional

import trimesh

from .render_3d import VIEWS, render_view


def capture_views(mesh: trimesh.Trimesh, out_dir: Path, views: Optional[list] = None,
                  progress: Optional[Callable[[int, str], None]] = None) -> Dict[str, Path]:
    say = progress or (lambda pct, msg: None)
    names = views or list(VIEWS)
    files: Dict[str, Path] = {}
    for i, name in enumerate(names):
        say(int(100 * i / len(names)), f"Rendering 3D view: {name}")
        files[f"3d_{name}"] = render_view(mesh, out_dir / f"3d_{name}.png", name)
    return files
