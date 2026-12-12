"""Orchestration: projects, generation pipelines, file registration, reports."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from ..cad.cad_export import dxf_to_png
from ..cad.dxf_generator import generate_dxf_files
from ..config import settings
from ..database import SessionLocal
from ..measurements import Layout, build_layout, compute_quantities, schedule_frames
from ..model3d.building_3d import Building3D
from ..model3d.mesh_generator import export_mesh_files, optional_open3d_check
from ..models import GeneratedFile, Project
from ..rendering.render_2d import render_all_2d, render_elevations, render_plan, render_section, render_site
from ..rendering.screenshot import capture_views
from ..schemas import DimensionsIn, FileOut
from ..utils import dumps_json, project_output_dir, rel_to_static, static_url
from ..variables import BuildingParams
from .image_processing import DetectedPlan, layout_from_detection
from .zip_service import ZIP_NAME, build_zip

Progress = Callable[[int, str], None]
_noop: Progress = lambda pct, msg: None  # noqa: E731


# ---------------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------------
def params_from_dimensions(dims: DimensionsIn | dict) -> BuildingParams:
    data = dims.model_dump() if hasattr(dims, "model_dump") else dict(dims)
    return BuildingParams.from_dict(data).validate()


def create_or_update_project(db: Session, project_id: Optional[int], dims: DimensionsIn,
                             user_id: Optional[int] = None) -> Project:
    params = params_from_dimensions(dims)
    project = db.get(Project, project_id) if project_id else None
    if project_id and not project:
        raise LookupError(f"Project {project_id} not found")
    if not project:
        project = Project(user_id=user_id, name=params.project_name)
        db.add(project)
    project.name = params.project_name
    project.length_mm, project.breadth_mm, project.floors = params.length, params.breadth, params.floors
    project.dimensions_json = json.dumps(params.to_dict())
    db.commit()
    db.refresh(project)
    return project


def file_out(f: GeneratedFile) -> FileOut:
    return FileOut(id=f.id, kind=f.kind, label=f.label, filename=f.filename, size_bytes=f.size_bytes,
                   url="/static/" + f.rel_path, created_at=f.created_at)


def register_file(db: Session, project: Project, path: Path, kind: str, label: str) -> GeneratedFile:
    """Insert or refresh the DB row for a generated file."""
    rel = rel_to_static(path)
    row = db.query(GeneratedFile).filter_by(project_id=project.id, rel_path=rel).first()
    size = path.stat().st_size if path.exists() else 0
    if row:
        row.size_bytes, row.created_at, row.label, row.kind = size, datetime.utcnow(), label, kind
    else:
        row = GeneratedFile(project_id=project.id, kind=kind, label=label, filename=path.name, rel_path=rel, size_bytes=size)
        db.add(row)
    db.commit()
    return row


def latest_project(db: Session) -> Optional[Project]:
    return db.query(Project).order_by(Project.id.desc()).first()


def find_file(db: Session, project_id: int, kind: str, filename: Optional[str] = None) -> Optional[GeneratedFile]:
    q = db.query(GeneratedFile).filter_by(project_id=project_id, kind=kind)
    if filename:
        q = q.filter_by(filename=filename)
    return q.order_by(GeneratedFile.id.desc()).first()


# ---------------------------------------------------------------------------
# layouts (generated, or replaced by the detected plan from an uploaded image)
# ---------------------------------------------------------------------------
def resolve_layouts(project: Project, params: BuildingParams, use_detected: bool):
    ground, typical = build_layout(params, "ground"), build_layout(params, "typical")
    note = None
    if use_detected and project.detection_json:
        plan = DetectedPlan(**{k: (tuple(v) if k in ("image_size_px", "scale_mm_per_px", "origin_px") else v)
                               for k, v in json.loads(project.detection_json).items()})
        det_g, det_t = layout_from_detection(params, plan, "ground"), layout_from_detection(params, plan, "typical")
        if det_g and det_t:
            return det_g, det_t, "Using walls/doors/windows detected from the uploaded plan image"
        note = "Uploaded plan had too little detectable geometry; the parametric layout was used instead"
    return ground, typical, note


# ---------------------------------------------------------------------------
# pipelines (each opens its own DB session - they run in a worker thread)
# ---------------------------------------------------------------------------
def _with_project(project_id: int):
    db = SessionLocal()
    project = db.get(Project, project_id)
    if not project:
        db.close()
        raise LookupError(f"Project {project_id} not found")
    return db, project, BuildingParams.from_dict(project.dimensions)


def run_cad(project_id: int, use_detected: bool = False, progress: Progress = _noop,
            with_zip: bool = True) -> Dict:
    """DXF files, DXF preview image and the 2D plan / site PNGs."""
    db, project, params = _with_project(project_id)
    try:
        project.status = "generating-cad"
        db.commit()
        out = project_output_dir(project_id)
        ground, typical, note = resolve_layouts(project, params, use_detected)
        sub = lambda a, b: (lambda pct, msg: progress(int(a + (b - a) * pct / 100), msg))  # noqa: E731

        dxf = generate_dxf_files(params, out / "dxf", ground, typical, sub(0, 55))
        for key, path in dxf.items():
            if key in ("building", "building_R2010"):
                register_file(db, project, path, "dxf", {"building": "Combined DXF (all sheets)",
                                                         "building_R2010": "AutoCAD 2010 compatible DXF"}[key])
            else:
                register_file(db, project, path, "dxf-sheet", f"DXF sheet: {key.replace('_', ' ')}")
        progress(58, "Rendering DXF preview")
        prev = dxf_to_png(dxf["building"], out / "images" / "dxf_preview.png")
        register_file(db, project, prev, "image", "DXF preview (all sheets)")
        png = render_all_2d(params, ground, typical, out / "images", sub(60, 92), include_elevations=False)
        for k, p in png.items():
            register_file(db, project, p, "image", k.replace("_", " ").title())
        _write_reports(db, project, params, ground, typical, out)
        project.status = "cad-ready"
        db.commit()
        if with_zip:
            progress(97, "Updating download_project.zip")
            _zip(db, project, params, out)
        progress(100, "CAD generation complete")
        return {"summary": compute_quantities(params, ground, typical), "message": note or "CAD drawings generated"}
    finally:
        db.close()


def run_elevation(project_id: int, use_detected: bool = False, progress: Progress = _noop,
                  with_zip: bool = True) -> Dict:
    db, project, params = _with_project(project_id)
    try:
        out = project_output_dir(project_id)
        ground, typical, note = resolve_layouts(project, params, use_detected)
        progress(10, "Rendering 4 elevations")
        for k, p in render_elevations(params, ground, typical, out / "images").items():
            register_file(db, project, p, "image", k.replace("_", " ").title())
        progress(75, "Rendering section A-A")
        p = render_section(params, ground, typical, out / "images" / "section_AA.png")
        register_file(db, project, p, "image", "Section A-A")
        project.status = "elevation-ready"
        db.commit()
        if with_zip:
            _zip(db, project, params, out)
        progress(100, "Elevations and section complete")
        return {"summary": {}, "message": "Front, rear, left, right elevations and section generated"}
    finally:
        db.close()


def run_3d(project_id: int, use_detected: bool = False, progress: Progress = _noop,
           with_zip: bool = True) -> Dict:
    db, project, params = _with_project(project_id)
    try:
        project.status = "generating-3d"
        db.commit()
        out = project_output_dir(project_id)
        ground, typical, note = resolve_layouts(project, params, use_detected)
        sub = lambda a, b: (lambda pct, msg: progress(int(a + (b - a) * pct / 100), msg))  # noqa: E731
        builder = Building3D(params, ground, typical).build(sub(0, 40))
        progress(42, "Exporting OBJ / STL / GLB")
        files = export_mesh_files(builder, out / "3d")
        labels = {"obj": "3D model (OBJ)", "stl": "3D model (STL)", "glb": "3D model (GLB, for the web viewer)"}
        for k, p in files.items():
            register_file(db, project, p, k, labels[k])
        stats = builder.stats()
        stats.update(optional_open3d_check(files["obj"]))
        (out / "3d" / "mesh_stats.json").write_text(dumps_json(stats))
        register_file(db, project, out / "3d" / "mesh_stats.json", "json", "3D mesh statistics")
        mesh = builder.to_mesh()
        shots = capture_views(mesh, out / "images", progress=sub(50, 95))
        for k, p in shots.items():
            register_file(db, project, p, "image", "3D " + k[3:].replace("_", " "))
        project.status = "3d-ready"
        db.commit()
        if with_zip:
            _zip(db, project, params, out)
        progress(100, "3D model complete")
        return {"summary": stats, "message": "3D model and renders generated"}
    finally:
        db.close()


def run_all(project_id: int, use_detected: bool = False, progress: Progress = _noop) -> Dict:
    def span(a, b):
        return lambda pct, msg: progress(int(a + (b - a) * pct / 100), msg)

    r1 = run_cad(project_id, use_detected, span(0, 40), with_zip=False)
    run_elevation(project_id, use_detected, span(40, 60), with_zip=False)
    r3 = run_3d(project_id, use_detected, span(60, 95), with_zip=False)
    db, project, params = _with_project(project_id)
    try:
        progress(96, "Creating download_project.zip")
        _zip(db, project, params, project_output_dir(project_id))
        project.status = "complete"
        db.commit()
    finally:
        db.close()
    progress(100, "All outputs generated")
    return {"summary": {**r1["summary"], "mesh": r3["summary"]}, "message": "All drawings, models and the ZIP were generated"}


# ---------------------------------------------------------------------------
# reports and zip
# ---------------------------------------------------------------------------
def _write_reports(db: Session, project: Project, params: BuildingParams, ground: Layout, typical: Layout,
                   out: Path) -> None:
    rep = out / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    q = compute_quantities(params, ground, typical)
    (rep / "metadata.json").write_text(dumps_json({"project": project.name, "dimensions": params.to_dict(),
                                                    "quantities": q}))
    frames = schedule_frames(params, ground, typical)
    for name, df in frames.items():
        df.to_csv(rep / f"{name}_schedule.csv", index=False)
    lines = [
        f"PROJECT REPORT - {project.name}", "=" * 60,
        f"Plot footprint        : {params.length / 1000:.2f} m x {params.breadth / 1000:.2f} m ({q['footprint_m2']} m2)",
        f"Floors                : Ground + {params.floors - 1} = {params.floors}",
        f"Floor height          : {params.floor_height:.0f} mm",
        f"Building height       : {q['building_height_m']} m (to roof slab); {q['overall_height_with_parapet_m']} m with parapet",
        f"Walls                 : outer {params.outer_wall:.0f} mm, inner {params.inner_wall:.0f} mm",
        f"Staircase             : {params.stair_width:.0f} x {params.stair_depth:.0f} mm",
        f"Lift                  : {params.lift_width:.0f} x {params.lift_depth:.0f} mm",
        f"Main entrance         : {params.entrance_width:.0f} mm",
        "", "AREAS",
        f"  Total built-up area : {q['total_built_up_area_m2']} m2",
        f"  Carpet / typical fl.: {q['carpet_area_typical_m2']} m2",
        f"  Carpet total        : {q['carpet_area_total_m2']} m2",
        f"  Balconies / floor   : {q['balcony_area_per_typical_floor_m2']} m2",
        "", "QUANTITIES",
        f"  Wall volume         : {q['wall_volume_m3']} m3",
        f"  Slab volume         : {q['slab_volume_m3']} m3",
        f"  Doors (total)       : {q['doors_total']}",
        f"  Windows (total)     : {q['windows_total']}",
        "", "ROOM SCHEDULE (typical floor)", frames["rooms"][frames["rooms"]["floor"].str.startswith("Typical")]
        .to_string(index=False),
        "", "NOTE: conceptual dimensions for a student / concept project - not approved construction drawings.",
    ]
    (rep / "building_report.txt").write_text("\n".join(lines), encoding="utf-8")
    for f in sorted(rep.iterdir()):
        register_file(db, project, f, "report" if f.suffix == ".txt" else "json" if f.suffix == ".json" else "csv",
                      f"Report: {f.stem.replace('_', ' ')}")


def _zip(db: Session, project: Project, params: BuildingParams, out: Path) -> Path:
    db.refresh(project)
    meta = {"project_id": project.id, "project_name": project.name, "status": project.status,
            "dimensions": params.to_dict(),
            "files": [{"kind": f.kind, "label": f.label, "path": f.rel_path.split(f"project_{project.id}/", 1)[-1]}
                      for f in project.files if f.kind != "zip"]}
    z = build_zip(out, meta, ZIP_NAME)
    register_file(db, project, z, "zip", "Complete project ZIP")
    return z
