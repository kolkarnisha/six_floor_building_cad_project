"""POST /generate-dxf"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas import GenerateRequest, GenerationResult
from ..services import building_service as svc
from ..utils import get_current_user_optional
from .building_routes import run_job

router = APIRouter(tags=["generate"])


@router.post("/generate-dxf", response_model=GenerationResult)
async def generate_dxf(req: GenerateRequest, db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    """Site layout, ground + typical plans, 4 elevations and section as DXF (combined and per sheet),
    an AutoCAD 2010 compatible DXF, a DXF preview image and plan PNGs."""
    return await run_job("generate-dxf", req, db, user, svc.run_cad, "DXF generated")
