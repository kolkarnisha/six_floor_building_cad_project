"""Projects, auth, generate-all, preview and download routes + the shared job runner."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Download, GeneratedFile, Project, User
from ..schemas import FileOut, GenerateRequest, GenerationResult, ProjectOut, TokenOut, UserCreate
from ..services import building_service as svc
from ..utils import (create_access_token, get_current_user_optional, hash_password, verify_password)
from ..websocket.progress import manager

router = APIRouter()
templates = Jinja2Templates(directory=str(settings.TEMPLATE_DIR))


# ---------------------------------------------------------------------------
# shared job runner (used by dxf_routes / render_routes as well)
# ---------------------------------------------------------------------------
async def run_job(job: str, req: GenerateRequest, db: Session, user: Optional[User],
                  fn: Callable, done_message: str) -> GenerationResult:
    try:
        project = svc.create_or_update_project(db, req.project_id, req.dimensions, user.id if user else None)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    loop = asyncio.get_running_loop()
    cb = manager.callback(req.client_id, loop, job)
    cb(1, f"Starting {job}")
    try:
        result = await run_in_threadpool(fn, project.id, req.use_detected_plan, cb)
    except Exception as exc:
        manager.finish(req.client_id, loop, job, f"{job} failed: {exc}", ok=False)
        raise
    manager.finish(req.client_id, loop, job, result.get("message") or done_message)
    db.expire_all()
    project = db.get(Project, project.id)
    return GenerationResult(project_id=project.id, status=project.status, message=result.get("message") or done_message,
                            files=[svc.file_out(f) for f in project.files], summary=result.get("summary", {}))


@router.post("/generate-all", response_model=GenerationResult, tags=["generate"])
async def generate_all(req: GenerateRequest, db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    """Site + plans + DXF + elevations + section + 3D model + renders + reports + ZIP."""
    return await run_job("generate-all", req, db, user, svc.run_all, "All outputs generated")


# ---------------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------------
def _project_out(p: Project) -> ProjectOut:
    return ProjectOut(id=p.id, name=p.name, status=p.status, length_mm=p.length_mm, breadth_mm=p.breadth_mm,
                      floors=p.floors, dimensions=p.dimensions, created_at=p.created_at,
                      files=[svc.file_out(f) for f in sorted(p.files, key=lambda f: f.id)])


@router.get("/api/projects", response_model=list[ProjectOut], tags=["projects"])
def list_projects(db: Session = Depends(get_db), limit: int = Query(30, le=200)):
    return [_project_out(p) for p in db.query(Project).order_by(Project.id.desc()).limit(limit)]


@router.get("/api/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
def get_project(project_id: int, db: Session = Depends(get_db)):
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    return _project_out(p)


@router.delete("/api/projects/{project_id}", tags=["projects"])
def delete_project(project_id: int, db: Session = Depends(get_db)):
    import shutil
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    db.query(Download).filter_by(project_id=project_id).delete()
    db.delete(p)
    db.commit()
    for base in (settings.OUTPUT_DIR, settings.UPLOAD_DIR):
        shutil.rmtree(base / f"project_{project_id}", ignore_errors=True)
    return {"deleted": project_id}


# ---------------------------------------------------------------------------
# preview
# ---------------------------------------------------------------------------
@router.get("/preview", tags=["preview"])
def preview(request: Request, project_id: Optional[int] = None, format: str = "html", db: Session = Depends(get_db)):
    """HTML preview page; add ?format=json for the machine readable listing."""
    p = db.get(Project, project_id) if project_id else svc.latest_project(db)
    if format == "json":
        if not p:
            raise HTTPException(404, "No project yet. Generate something first.")
        return JSONResponse(_project_out(p).model_dump(mode="json"))
    return templates.TemplateResponse(request, "preview.html", {"project_id": p.id if p else "", "app_name": settings.APP_NAME})


# ---------------------------------------------------------------------------
# downloads
# ---------------------------------------------------------------------------
def _download(db: Session, request: Request, project_id: Optional[int], kind: str, filename: Optional[str],
              user: Optional[User]) -> FileResponse:
    p = db.get(Project, project_id) if project_id else svc.latest_project(db)
    if not p:
        raise HTTPException(404, "No project found. Generate something first.")
    row = svc.find_file(db, p.id, kind, filename)
    if not row:
        raise HTTPException(404, f"No '{kind}' file has been generated for project {p.id} yet.")
    path = (settings.STATIC_DIR / row.rel_path).resolve()
    if not path.is_file() or settings.STATIC_DIR.resolve() not in path.parents:
        raise HTTPException(404, "File missing on disk")
    db.add(Download(project_id=p.id, file_id=row.id, user_id=user.id if user else None, filename=row.filename,
                    client_ip=request.client.host if request.client else None))
    db.commit()
    return FileResponse(path, filename=row.filename)


@router.get("/download-zip", tags=["download"])
def download_zip(request: Request, project_id: Optional[int] = None, db: Session = Depends(get_db),
                 user=Depends(get_current_user_optional)):
    return _download(db, request, project_id, "zip", None, user)


@router.get("/download-dxf", tags=["download"])
def download_dxf(request: Request, project_id: Optional[int] = None, name: Optional[str] = Query(
        None, description="e.g. building.dxf (default) or building_R2010.dxf"),
        db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    return _download(db, request, project_id, "dxf", name or "building.dxf", user)


@router.get("/download-obj", tags=["download"])
def download_obj(request: Request, project_id: Optional[int] = None, db: Session = Depends(get_db),
                 user=Depends(get_current_user_optional)):
    return _download(db, request, project_id, "obj", None, user)


@router.get("/download-stl", tags=["download"])
def download_stl(request: Request, project_id: Optional[int] = None, db: Session = Depends(get_db),
                 user=Depends(get_current_user_optional)):
    return _download(db, request, project_id, "stl", None, user)


@router.get("/download-glb", tags=["download"])
def download_glb(request: Request, project_id: Optional[int] = None, db: Session = Depends(get_db),
                 user=Depends(get_current_user_optional)):
    return _download(db, request, project_id, "glb", None, user)


@router.get("/download-file/{file_id}", tags=["download"])
def download_file(file_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user_optional)):
    row = db.get(GeneratedFile, file_id)
    if not row:
        raise HTTPException(404, "File not found")
    return _download(db, request, row.project_id, row.kind, row.filename, user)


@router.get("/api/downloads", tags=["download"])
def download_history(db: Session = Depends(get_db), limit: int = Query(50, le=500)):
    rows = db.query(Download).order_by(Download.id.desc()).limit(limit).all()
    return [{"id": r.id, "project_id": r.project_id, "filename": r.filename, "at": r.downloaded_at} for r in rows]


# ---------------------------------------------------------------------------
# auth (optional - the generator works anonymously)
# ---------------------------------------------------------------------------
@router.post("/auth/register", response_model=TokenOut, tags=["auth"])
def register(body: UserCreate, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(409, "Username already taken")
    u = User(username=body.username, email=body.email, hashed_password=hash_password(body.password))
    db.add(u)
    db.commit()
    return TokenOut(access_token=create_access_token(u.username))


@router.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    u = db.query(User).filter(User.username == form.username).first()
    if not u or not verify_password(form.password, u.hashed_password):
        raise HTTPException(401, "Incorrect username or password")
    return TokenOut(access_token=create_access_token(u.username))
