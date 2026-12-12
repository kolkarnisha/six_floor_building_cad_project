"""POST /upload-plan - store a floor-plan / AutoCAD reference image and convert it into CAD entities."""
from __future__ import annotations

import json
from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..cad.dxf_generator import write_dxf
from ..config import settings
from ..database import get_db
from ..measurements import Layout, Prim
from ..models import Project
from ..schemas import DimensionsIn, UploadResult
from ..services import building_service as svc
from ..services.image_processing import draw_overlay, layout_from_detection, process_plan_image, save_plan_json
from ..cad import floor_generator
from ..utils import get_current_user_optional, project_output_dir, project_upload_dir, safe_filename, static_url

router = APIRouter(tags=["upload"])


@router.post("/upload-plan", response_model=UploadResult)
async def upload_plan(
    file: UploadFile = File(...),
    plan_type: str = Form("floor_plan", description="floor_plan | autocad_reference"),
    project_id: Optional[int] = Form(None),
    length: float = Form(30000), breadth: float = Form(18000),
    db: Session = Depends(get_db), user=Depends(get_current_user_optional),
):
    if plan_type not in ("floor_plan", "autocad_reference"):
        raise HTTPException(422, "plan_type must be floor_plan or autocad_reference")
    ext = "." + (file.filename or "").rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else ""
    if ext not in settings.ALLOWED_IMAGE_EXT:
        raise HTTPException(415, f"Unsupported file type. Allowed: {', '.join(settings.ALLOWED_IMAGE_EXT)}")
    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {settings.MAX_UPLOAD_MB} MB")
    if not data:
        raise HTTPException(400, "Empty file")

    try:
        dims = DimensionsIn(length=length, breadth=breadth)
        project = svc.create_or_update_project(db, project_id, dims, user.id if user else None) \
            if not project_id else db.get(Project, project_id)
    except (ValueError, LookupError) as exc:
        raise HTTPException(422, str(exc))
    if not project:
        raise HTTPException(404, "Project not found")

    dest = project_upload_dir(project.id) / f"{plan_type}_{safe_filename(file.filename or 'plan.png')}"
    dest.write_bytes(data)
    if plan_type == "floor_plan":
        project.plan_image = str(dest.relative_to(settings.STATIC_DIR).as_posix())
    else:
        project.reference_image = str(dest.relative_to(settings.STATIC_DIR).as_posix())
    db.commit()

    params = svc.params_from_dimensions(project.dimensions or dims)
    out = project_output_dir(project.id) / "detected"
    try:
        plan, img = await run_in_threadpool(process_plan_image, dest, params, plan_type)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    overlay = await run_in_threadpool(draw_overlay, img, plan, out / f"{plan_type}_detection.png")
    save_plan_json(plan, out / f"{plan_type}_detection.json")
    dxf_url = None
    layout = layout_from_detection(params, plan, "typical")
    if layout:
        prims = floor_generator.plan_primitives(layout, "DETECTED PLAN (FROM IMAGE)", with_dims=False)
        dxf_path = write_dxf(out / f"{plan_type}_detected.dxf", {"detected": prims})
        svc.register_file(db, project, dxf_path, "dxf-sheet", "DXF converted from the uploaded image")
        dxf_url = static_url(dxf_path)
    svc.register_file(db, project, overlay, "image", "Detection overlay")
    if plan_type == "floor_plan":
        project.detection_json = json.dumps(asdict(plan))
        db.commit()
    return UploadResult(project_id=project.id, plan_type=plan_type, filename=dest.name,
                        url="/static/" + str(dest.relative_to(settings.STATIC_DIR).as_posix()),
                        detection=plan.summary(), overlay_url=static_url(overlay), dxf_url=dxf_url)
