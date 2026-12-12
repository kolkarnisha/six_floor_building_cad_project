"""ZIP export of every generated artefact of a project."""
from __future__ import annotations

import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..utils import dumps_json

ZIP_NAME = "download_project.zip"


def build_zip(project_dir: Path, metadata: Optional[dict] = None, zip_name: str = ZIP_NAME) -> Path:
    """Zips project_dir (excluding any previous zip) and embeds metadata.json."""
    out = project_dir / zip_name
    if out.exists():
        out.unlink()
    meta = dict(metadata or {})
    meta["generated_at"] = datetime.utcnow().isoformat() + "Z"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(project_dir.rglob("*")):
            if f.is_file() and f != out and f.suffix != ".zip":
                z.write(f, f.relative_to(project_dir).as_posix())
        z.writestr("metadata.json", dumps_json(meta))
    return out
