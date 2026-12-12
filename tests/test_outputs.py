import ezdxf
import trimesh

from app.cad.dxf_generator import generate_dxf_files
from app.measurements import build_layout
from app.model3d.building_3d import Building3D
from app.model3d.mesh_generator import export_mesh_files
from app.variables import BuildingParams


def test_dxf_files_are_valid(tmp_path):
    files = generate_dxf_files(BuildingParams(), tmp_path)
    assert {"building", "building_R2010", "site_layout", "ground_floor_plan", "typical_floor_plan",
            "front_elevation", "rear_elevation", "left_elevation", "right_elevation", "section_AA"} <= set(files)
    doc = ezdxf.readfile(files["building"])
    assert not doc.audit().errors
    layers = {l.dxf.name for l in doc.layers}
    assert {"WALL-OUTER", "WALL-INNER", "DOORS", "WINDOWS", "STAIRS", "LIFT", "COLUMNS", "BEAMS", "DIMENSIONS"} <= layers
    types = {e.dxftype() for e in doc.modelspace()}
    assert {"LINE", "LWPOLYLINE", "ARC", "TEXT", "HATCH", "DIMENSION", "CIRCLE"} <= types
    assert ezdxf.readfile(files["building_R2010"]).dxfversion == "AC1024"


def test_3d_model_exports_and_height(tmp_path):
    p = BuildingParams()
    mb = Building3D(p, build_layout(p, "ground"), build_layout(p, "typical")).build()
    f = export_mesh_files(mb, tmp_path)
    assert all(f[k].stat().st_size > 1000 for k in ("obj", "stl", "glb"))
    mesh = trimesh.load(f["stl"])
    b = mesh.bounds
    # roof slab at 18.3 m, parapet +1.0 m, stair headroom +2.4 m (+0.15 m cap)
    assert 20.5 < b[1][2] < 21.0
    scene = trimesh.load(f["glb"])
    assert "glass" in scene.geometry
