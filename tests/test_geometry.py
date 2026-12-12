import pytest

from app.measurements import build_layout, compute_quantities, site_layout
from app.variables import BuildingParams


def test_brief_defaults():
    p = BuildingParams()
    assert (p.length, p.breadth, p.floors) == (30000, 18000, 6)
    assert p.total_height == 18300          # 6 x 3050 = 18.3 m
    assert p.outer_wall == 230 and p.inner_wall == 115
    assert (p.stair_width, p.stair_depth) == (3000, 5000)
    assert (p.lift_width, p.lift_depth) == (2000, 2000)


@pytest.mark.parametrize("ft", ["ground", "typical"])
def test_rooms_tile_the_footprint(ft):
    p = BuildingParams()
    lay = build_layout(p, ft)
    interior = (p.length - p.outer_wall) * (p.breadth - p.outer_wall) / 1e6
    assert sum(r.area_m2 for r in lay.rooms) == pytest.approx(interior, rel=1e-6)


def test_core_sizes_and_entrance():
    p = BuildingParams()
    g = build_layout(p, "ground")
    sx0, sy0, sx1, sy1 = g.stair
    assert (sx1 - sx0, sy1 - sy0) == (3000, 5000)
    lx0, ly0, lx1, ly1 = g.lift
    assert (lx1 - lx0, ly1 - ly0) == (2000, 2000)
    ent = [o for o in g.openings if o.mark == "MD"]
    assert len(ent) == 1 and ent[0].width == 2000


def test_wall_thickness_and_openings_cut_walls():
    lay = build_layout(BuildingParams(), "typical")
    assert {w.t for w in lay.walls if w.exterior} == {230}
    assert {w.t for w in lay.walls if not w.exterior} == {115}
    assert len(lay.pieces()) > len(lay.walls)        # gaps for doors / windows


def test_typical_floor_has_balconies_ground_does_not():
    assert build_layout(BuildingParams(), "typical").balconies
    assert not build_layout(BuildingParams(), "ground").balconies


def test_quantities():
    p = BuildingParams()
    q = compute_quantities(p, build_layout(p, "ground"), build_layout(p, "typical"))
    assert q["building_height_m"] == 18.3 and q["footprint_m2"] == 540.0


def test_validation_rejects_bad_dimensions():
    with pytest.raises(ValueError):
        BuildingParams(length=10000).validate()
    with pytest.raises(ValueError):
        BuildingParams(stair_depth=9000).validate()


def test_site_layout_parking_inside_plot():
    p = BuildingParams()
    s = site_layout(p)
    x0, y0, x1, y1 = s["plot"]
    assert len(s["bays"]) == 6
    for b in s["bays"]:
        assert x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1
