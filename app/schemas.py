"""Pydantic request / response models."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DimensionsIn(BaseModel):
    """Manual dimensions in millimetres. Every field is optional; defaults match the brief."""
    project_name: str = Field("Six Floor Residential Building", max_length=160)
    length: float = Field(30000, ge=10000, le=120000)
    breadth: float = Field(18000, ge=8000, le=80000)
    floors: int = Field(6, ge=2, le=12)
    floor_height: float = Field(3050, ge=2400, le=5000)
    roof_height: float = Field(1000, ge=300, le=3000)
    outer_wall: float = Field(230, ge=100, le=600)
    inner_wall: float = Field(115, ge=75, le=400)
    entrance_width: float = Field(2000, ge=900, le=4000)
    stair_width: float = Field(3000, ge=1800, le=6000)
    stair_depth: float = Field(5000, ge=2500, le=9000)
    lift_width: float = Field(2000, ge=1200, le=4000)
    lift_depth: float = Field(2000, ge=1200, le=4000)
    corridor_width: float = Field(3000, ge=1000, le=4000)
    balcony_depth: float = Field(1500, ge=600, le=3000)
    setback_front: float = Field(10000, ge=3000, le=40000)
    setback_rear: float = Field(3000, ge=1000, le=30000)
    setback_side: float = Field(3000, ge=1000, le=30000)
    parking_bays: int = Field(6, ge=0, le=20)


class GenerateRequest(BaseModel):
    project_id: Optional[int] = None
    client_id: Optional[str] = Field(None, max_length=64, description="WebSocket client id for progress events")
    dimensions: DimensionsIn = DimensionsIn()
    use_detected_plan: bool = False


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    label: str
    filename: str
    size_bytes: int
    url: str = ""
    created_at: Optional[datetime] = None


class ProjectOut(BaseModel):
    id: int
    name: str
    status: str
    length_mm: float
    breadth_mm: float
    floors: int
    dimensions: Dict[str, Any] = {}
    created_at: Optional[datetime] = None
    files: List[FileOut] = []


class GenerationResult(BaseModel):
    project_id: int
    status: str
    message: str
    files: List[FileOut] = []
    summary: Dict[str, Any] = {}


class UploadResult(BaseModel):
    project_id: int
    plan_type: str
    filename: str
    url: str
    detection: Dict[str, Any] = {}
    overlay_url: Optional[str] = None
    dxf_url: Optional[str] = None


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    email: Optional[str] = Field(None, max_length=190)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
