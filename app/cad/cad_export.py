"""Export helpers: DXF preview image and an optional live AutoCAD (COM) bridge.

The AutoCAD 2010 compatible file (building_R2010.dxf) is written natively by
``dxf_generator.generate_dxf_files`` using ezdxf's R2010 writer.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from ezdxf.addons.drawing import Frontend, RenderContext  # noqa: E402
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration  # noqa: E402
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend  # noqa: E402
from loguru import logger  # noqa: E402

from ..measurements import Layout  # noqa: E402


def dxf_to_png(dxf_path: Path, png_path: Path, dpi: int = 130, size=(18, 12)) -> Path:
    """Render a DXF file to PNG with ezdxf's drawing add-on (this is the 'DXF preview')."""
    doc = ezdxf.readfile(dxf_path)
    fig = plt.figure(figsize=size, dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR)
    ctx = RenderContext(doc)
    Frontend(ctx, MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace(), finalize=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=dpi, facecolor="white")
    plt.close(fig)
    return png_path


def send_to_autocad(layout: Layout) -> bool:
    """Draw the floor plan inside a running AutoCAD session (Windows + AutoCAD + pyautocad only)."""
    try:
        from pyautocad import APoint, Autocad  # type: ignore
    except Exception as exc:  # pragma: no cover - platform specific
        logger.warning("pyautocad unavailable ({}): skipping live AutoCAD export", exc)
        return False
    try:  # pragma: no cover - needs AutoCAD
        acad = Autocad(create_if_not_exists=True)
        for w in layout.pieces():
            if w.orient == "h":
                acad.model.AddLine(APoint(w.a, w.c), APoint(w.b, w.c))
            else:
                acad.model.AddLine(APoint(w.c, w.a), APoint(w.c, w.b))
        acad.doc.Regen(1)
        return True
    except Exception as exc:  # pragma: no cover
        logger.warning("AutoCAD COM export failed: {}", exc)
        return False
