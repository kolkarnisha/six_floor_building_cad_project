# Six-Floor Building CAD Generator

FastAPI application that turns a handful of dimensions (and optionally a floor-plan image) into:

| Output | Files |
|---|---|
| 2D CAD | site layout, ground + typical floor plans, front / rear / left / right elevations, section A-A (PNG) |
| DXF (ezdxf) | `building.dxf` (all sheets), `building_R2010.dxf` (AutoCAD 2010 compatible), one DXF per sheet |
| 3D (trimesh) | `building.obj`, `building.stl`, `building.glb` + four rendered views |
| Reports | `building_report.txt`, `metadata.json`, room / door / window schedules (CSV) |
| ZIP | `download_project.zip` containing all of the above |

Default building (from the brief, all in mm): 30 000 x 18 000, Ground + 5 floors, floor height 3 050
(6 x 3 050 = **18.3 m** to the roof slab), 1 000 parapet, walls 230 / 115, entrance 2 000,
staircase 3 000 x 5 000, lift 2 000 x 2 000.

> These are conceptual dimensions for a study / student project, not approved construction drawings.
> Structure, stair rules, fire egress and local regulations need a licensed architect / engineer.

## Run

```bash
python -m venv .venv && source .venv/bin/activate      # Python 3.10 - 3.12 recommended (open3d / vtk wheels)
pip install -r requirements.txt
# edit .env (MySQL credentials) - or leave it: the app falls back to SQLite automatically
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000> - API docs at `/docs`, health at `/health`.

### MySQL

```sql
CREATE DATABASE building_cad CHARACTER SET utf8mb4;
```
Set `DB_USER / DB_PASSWORD / DB_HOST / DB_NAME` (or `DATABASE_URL`) in `.env`. Tables
(`users`, `projects`, `generated_files`, `downloads`) are created at start-up. If MySQL cannot be
reached and `DB_FALLBACK_SQLITE=true`, a local `building_cad.sqlite3` is used and a warning is logged.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/upload-plan` | multipart: `file`, `plan_type` (`floor_plan` / `autocad_reference`), `project_id`, `length`, `breadth` |
| POST | `/generate-dxf` | DXF files + DXF preview + plan / site PNGs |
| POST | `/generate-elevation` | 4 elevations + section PNG |
| POST | `/generate-3d` | OBJ / STL / GLB + 3D renders |
| POST | `/generate-all` | everything + reports + ZIP |
| GET | `/preview` | HTML preview page (`?format=json` for data) |
| GET | `/download-zip` `/download-dxf` `/download-obj` `/download-stl` `/download-glb` | `?project_id=` (default: latest) |
| WS | `/progress?client_id=` | progress events `{type, job, percent, message}` |
| GET | `/api/projects`, `/api/projects/{id}`, `/api/downloads`, `/health` | housekeeping |
| POST | `/auth/register`, `/auth/login` | optional JWT accounts (the app works anonymously) |

The generate endpoints take JSON: `{"project_id": null, "client_id": "<ws id>", "dimensions": {...}, "use_detected_plan": false}`.

## How it works

* `measurements.py` builds a parametric floor layout (rooms, walls, openings, balconies, columns) and
  a shared 2D primitive format. The **same geometry** feeds the DXF writer, the PNG renderer and the 3D mesh,
  so drawings and model cannot drift apart.
* Layout: central 3 m corridor, four apartments per floor (A-D), stair + lift core on the north side of
  the corridor, entrance lobby (ground) / common lounge (upper floors) on the south side. Dimensions you
  enter are validated; impossible combinations are rejected with a clear message.
* Image upload: OpenCV finds thick axis-aligned strokes (walls), gaps in them (doors / windows), and
  free-space regions (rooms). Results are scaled to the entered length x breadth. It is a heuristic:
  it works on clean CAD-style plot images, and room segmentation can fail on open-plan drawings
  (it then reports a warning). Tick "use detected plan" to build DXF / 3D from the detected walls.
* 3D renders use matplotlib by default; set `USE_PYVISTA=true` for VTK off-screen rendering on a machine
  with GPU / OSMesa / xvfb.

## Notes on packages

`pyautocad` only installs on Windows (it drives a running AutoCAD through COM; `cad_export.send_to_autocad`).
`opencv-python-headless`, `mapbox-earcut` and `httpx` were added because the code needs them.
`ifcopenshell` and `pyglet` are installed as requested but are not used by the current pipeline;
`open3d` is used only for an optional mesh health check, `pyvista` only when `USE_PYVISTA=true`.
The browser 3D viewer loads three.js from a CDN, so it needs internet access; everything else is offline.

## Tests

```bash
pytest -q
```
