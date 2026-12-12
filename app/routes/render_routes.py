"""POST /generate-3d, POST /generate-elevation"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas import GenerateRequest, GenerationResult
from ..services import building_service as svc
from ..utils import get_current_user_optional
from .building_routes import run_job

router = APIRouter(tags=["generate"])


@router.post("/generate-3d", response_model=GenerationResult)
async def generate_3d(req: GenerateRequest, db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    """3D model (OBJ, STL, GLB) plus rendered views."""
    return await run_job("generate-3d", req, db, user, svc.run_3d, "3D model generated")


@router.post("/generate-elevation", response_model=GenerationResult)
async def generate_elevation(req: GenerateRequest, db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    """Front, rear, left and right elevations and the A-A section as PNG."""
    return await run_job("generate-elevation", req, db, user, svc.run_elevation, "Elevations generated")
