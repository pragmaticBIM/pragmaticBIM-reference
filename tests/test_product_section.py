"""Product build-up pictures: recipes, cutaway geometry, attaching and runner flags."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest
import yaml
from shapely.geometry import Polygon

import runner
from catalog import attach
from generators import product_section as ps

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA = ps.load_build_ups()
SECTIONS = {
    code: ps.generate_product_section(code, recipe, DATA["palette"])
    for code, recipe in DATA["build_ups"].items()
}


def _overlap(a: tuple, b: tuple) -> bool:
    return all(min(a[i + 1], b[i + 1]) - max(a[i], b[i]) > 1e-9 for i in (0, 2, 4))


def _as_shape(piece: ps.Piece, axis: str) -> ps.Shape:
    if piece.shape is not None:
        return piece.shape
    u0, u1, v0, v1, w0, w1 = piece.box
    if axis == "w":
        return ps.Shape("w", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], w0, w1)
    if axis == "u":
        return ps.Shape("u", [(u0, w0), (u1, w0), (u1, w1), (u0, w1)], v0, v1)
    return ps.Shape("v", [(v0, w0), (v1, w0), (v1, w1), (v0, w1)], u0, u1)


def _pieces_overlap(a: ps.Piece, b: ps.Piece) -> bool:
    if not _overlap(a.box, b.box):
        return False
    axis = (a.shape or b.shape).axis if (a.shape or b.shape) else "u"
    sa, sb = _as_shape(a, axis), _as_shape(b, axis)
    if sa.axis != sb.axis:
        return True
    if min(sa.c1, sb.c1) - max(sa.c0, sb.c0) <= 1e-9:
        return False
    return Polygon(sa.polygon).intersection(Polygon(sb.polygon)).area > 1e-9


# ── Recipes ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", sorted(DATA["build_ups"]))
def test_recipe_belongs_to_a_sheet(code):
    assert (REPO_ROOT / "products" / f"{code.lower()}.yaml").is_file()


def test_every_build_up_product_except_placeholders_has_a_recipe():
    families = ("swp", "ssp", "rcp", "fcp", "ccp", "wcp", "facp", "fdp")
    active: set[str] = set()
    deprecated: set[str] = set()
    for family in families:
        for path in (REPO_ROOT / "products").glob(f"{family}-*.yaml"):
            sheet = yaml.safe_load(path.read_text(encoding="utf-8"))
            code = path.stem.upper()
            if sheet.get("status") == "deprecated":
                deprecated.add(code)
            else:
                active.add(code)
    recipes = {code.upper() for code in DATA["build_ups"]}
    missing = active - recipes
    assert missing == {
        "SWP-OTH",
        "SSP-OTH",
        "RCP-OTH",
        "FCP-OTH",
        "CCP-OTH",
        "WCP-OTH",
        "FACP-OTHER",
        "FDP-OTH",
    }
    assert not (recipes & deprecated), f"deprecated family classes still have recipes: {sorted(recipes & deprecated)}"


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"material": "unobtainium"}, "not in the palette"),
        ({"thickness": 0}, "thickness must be positive"),
        ({"kind": "foam"}, "kind must be one of"),
        ({"defining": False}, "no part is marked defining"),
        ({"defining": "infill"}, "without an infill material"),
        ({"along": "w"}, "along must be u or v"),
    ],
)
def test_invalid_recipes_are_rejected(tmp_path, patch, message):
    part = {"kind": "layer", "material": "concrete", "thickness": 0.2, "defining": True, **patch}
    path = tmp_path / "build-ups.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "palette": {"concrete": [0.5, 0.5, 0.5]},
                "build_ups": {"SWP-TEST": {"orientation": "vertical", "parts": [part]}},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=message):
        ps.load_build_ups(path)


def test_accent_matches_the_renderer():
    isometric = pytest.importorskip("render.isometric")
    assert list(ps.ACCENT) == list(isometric._ACCENT_SOLID)


# ── Geometry ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", sorted(SECTIONS))
def test_one_proxy_per_piece_and_defining_in_accent(code):
    section = SECTIONS[code]
    proxies = section.ifc_file.by_type("IfcBuildingElementProxy")
    assert {p.GlobalId for p in proxies} == {piece.guid for piece in section.pieces}
    assert section.defining
    assert set(section.colors) == {piece.guid for piece in section.pieces}
    for guid, rgba in section.colors.items():
        assert (rgba == ps.ACCENT) == (guid in section.defining)


@pytest.mark.parametrize("code", sorted(SECTIONS))
def test_parts_stack_without_overlap(code):
    section = SECTIONS[code]
    parts = DATA["build_ups"][code]["parts"]
    w0 = 0.0
    for index, part in enumerate(parts):
        w1 = w0 + ps.drawn_thickness(part)
        for piece in (p for p in section.pieces if p.part_index == index):
            assert piece.box[4] < piece.box[5] <= w1 + 1e-9
            # Lifted panels / revision covers sit toward the camera of this part.
            if piece.box[4] < w0 - 1e-9:
                assert piece.role == "unit"
            else:
                assert piece.box[4] >= w0 - 1e-9
        w0 = w1
    solid = [p for p in section.pieces if p.role != "pipe"]  # pipes lie inside their screed
    for a, b in combinations(solid, 2):
        assert not _pieces_overlap(a, b), f"{code}: pieces of parts {a.part_index} and {b.part_index} overlap"


@pytest.mark.parametrize("code", sorted(SECTIONS))
def test_shaped_pieces_have_valid_profiles(code):
    for piece in SECTIONS[code].pieces:
        if piece.shape is not None:
            polygon = Polygon(piece.shape.polygon)
            assert polygon.is_valid and polygon.area > 0, f"{code}: invalid {piece.role} profile"
            assert piece.shape.c1 > piece.shape.c0


def test_camera_side_part_is_cut_back_furthest():
    section = SECTIONS["SWP-ORTBETON"]
    tops = [max(p.box[3] for p in section.pieces if p.part_index == i) for i in range(3)]
    ends = [max(p.box[1] for p in section.pieces if p.part_index == i) for i in range(3)]
    assert tops == sorted(tops) and tops[-1] == pytest.approx(ps.PIECE_HEIGHT)
    assert ends == sorted(ends) and ends[-1] == pytest.approx(ps.PIECE_LENGTH)


def test_thin_sheets_are_drawn_at_minimum_thickness():
    assert ps.drawn_thickness({"thickness": 0.0125, "plies": 2}) == pytest.approx(2 * ps.MIN_DRAWN_SHEET)
    assert ps.drawn_thickness({"thickness": 0.20}) == pytest.approx(0.20)


def test_membranes_are_drawn_thinner_than_other_sheets():
    membrane = ps.drawn_thickness({"material": "membrane", "thickness": 0.001})
    assert membrane == pytest.approx(ps.MIN_DRAWN_MEMBRANE) and membrane < ps.MIN_DRAWN_SHEET


def _single_part(part: dict, orientation: str = "vertical") -> ps.ProductSection:
    return ps.generate_product_section("TEST", {"orientation": orientation, "parts": [part]}, DATA["palette"])


def test_clt_boards_turn_from_ply_to_ply():
    section = _single_part({"kind": "layer", "material": "timber", "thickness": 0.12, "plies": 3, "boards": 0.15, "defining": True})
    by_ply = {}
    for piece in section.pieces:
        by_ply.setdefault(round(piece.box[4], 6), []).append(piece.box)
    first, second, third = (by_ply[k] for k in sorted(by_ply))
    assert all(b[1] - b[0] <= 0.15 + 1e-9 and b[3] - b[2] == pytest.approx(ps.PIECE_HEIGHT) for b in first)
    assert all(b[3] - b[2] <= 0.15 + 1e-9 and b[1] - b[0] == pytest.approx(ps.PIECE_LENGTH) for b in second)
    assert len(third) == len(first)


@pytest.mark.parametrize(("profile", "pair", "walls_per_stud"), [("c", False, 3), ("c", True, 6), ("box", False, 4)])
def test_hollow_profiles_are_sheet_walls_with_infill_inside(profile, pair, walls_per_stud):
    part = {"kind": "studs", "material": "steel", "thickness": 0.1, "width": 0.1, "spacing": 0.6,
            "offset": 0.3, "profile": profile, "pair": pair, "infill": "insulation", "defining": "members"}
    section = _single_part(part)
    members = [p for p in section.pieces if p.role == "member"]
    infill = [p for p in section.pieces if p.role == "infill"]
    assert len(members) == walls_per_stud * 2  # studs at 0.3 and 0.9 within 1.2
    assert all(min(b[1] - b[0], b[5] - b[4]) == pytest.approx(ps.DEFAULT_SHEET) for b in (m.box for m in members))
    assert infill and all(p.shape is not None for p in infill)
    assert {p.guid for p in members} == section.defining
    if profile == "box":
        assert len(infill) == 2 + 3  # one hollow per stud plus the three bays


def test_vault_is_beams_and_one_clay_body():
    section = SECTIONS["SSP-HOLZ-LEHM"]
    vault = next(i for i, part in enumerate(DATA["build_ups"]["SSP-HOLZ-LEHM"]["parts"]) if part["kind"] == "vault")
    roles = {p.role: p.guid in section.defining for p in section.pieces if p.part_index == vault}
    assert roles == {"member": True, "unit": True}
    clay = [p for p in section.pieces if p.part_index == vault and p.role == "unit"]
    beams = [p for p in section.pieces if p.part_index == vault and p.role == "member"]
    assert all(c.box[4] == pytest.approx(beams[0].box[4]) for c in clay)


def test_deck_concrete_stops_short_of_the_sheet():
    section = SECTIONS["SSP-COMPOSITE-DECK"]
    sheet = next(p for p in section.pieces if p.role == "member")
    concrete = next(p for p in section.pieces if p.role == "infill")
    assert sheet.box[1] - concrete.box[1] == pytest.approx(ps.DECK_SETBACK)
    assert sheet.guid in section.defining and concrete.guid not in section.defining


def test_deck_sheet_is_drawn_at_least_minimum_thickness():
    section = SECTIONS["SSP-COMPOSITE-DECK"]
    sheet = next(p for p in section.pieces if p.role == "member")
    # Drawn sheet wall thickness shows as the orange band height span of the profile path.
    assert Polygon(sheet.shape.polygon).area > 0
    # Rib valleys sit at least MIN_DRAWN_SHEET below the top of the part.
    ws = [w for _, w in sheet.shape.polygon]
    assert max(ws) - min(ws) >= ps.MIN_DRAWN_SHEET + 0.14 - 1e-9


def test_i_beam_studs_have_three_parts_per_member():
    part = {
        "kind": "studs", "material": "steel", "thickness": 0.28, "width": 0.16,
        "spacing": 0.7, "offset": 0.2, "profile": "i", "defining": True,
    }
    section = _single_part(part, orientation="horizontal")
    members = [p for p in section.pieces if p.role == "member"]
    # Two beams in PIECE_LENGTH_HORIZONTAL=1.6 with spacing 0.7 from offset 0.2 → at 0.2 and 0.9
    assert len(members) == 6  # 3 boxes × 2 beams
    flanges = [m for m in members if m.box[1] - m.box[0] == pytest.approx(0.16)]
    webs = [m for m in members if m.box[1] - m.box[0] < 0.16 - 1e-9]
    assert len(flanges) == 4 and len(webs) == 2
    assert all(w.box[4] > 0 and w.box[5] < 0.28 for w in webs)
    assert all(p.guid in section.defining for p in members)


def test_heating_pipes_lie_in_the_screed_and_stick_out():
    section = SECTIONS["FCP-SCREED-HEATED"]
    screed = next(p for p in section.pieces if p.part_index == 0 and p.role == "sheet")
    pipes = [p for p in section.pieces if p.role == "pipe"]
    assert len(pipes) >= 5
    for pipe in pipes:
        assert pipe.box[1] > screed.box[1]
        assert pipe.box[5] == pytest.approx(screed.box[5])
        assert pipe.guid not in section.defining


def test_standing_seam_sheets_fold_over_their_neighbour():
    section = SECTIONS["FaCP-METAL-SHEET-STANDING-SEAM"]
    pans = sorted((p for p in section.pieces if p.part_index == 0), key=lambda p: p.box[0])
    assert len(pans) >= 2
    first, second = Polygon(pans[0].shape.polygon), Polygon(pans[1].shape.polygon)
    assert first.bounds[2] > second.bounds[0]  # the fold reaches over the next sheet
    assert first.intersection(second).area < 1e-9


def test_floor_coverings_get_a_room_wall_with_skirting():
    section = SECTIONS["FCP-PARQUET"]
    context = [p for p in section.pieces if p.part_index == -1]
    assert len(context) == 2 and not any(p.guid in section.defining for p in context)
    wall, skirting = sorted(context, key=lambda p: p.box[2])
    assert wall.box[3] == pytest.approx(0.0) and skirting.box[5] == pytest.approx(0.0)


def test_access_floor_lifts_one_panel():
    section = SECTIONS["FCP-ACCESS-FLOOR"]
    panels = [p for p in section.pieces if p.part_index == 0]
    tops = {round(p.box[4], 6) for p in panels}
    assert len(tops) == 2
    assert min(tops) < 0
    assert sum(1 for p in panels if p.box[4] < 0) == 1


def test_cavity_floor_has_revision_opening_with_cover():
    section = SECTIONS["FCP-CAVITY-FLOOR"]
    deck = [p for p in section.pieces if p.part_index == 0]
    sheets = [p for p in deck if p.role == "sheet"]
    covers = [p for p in deck if p.role == "unit"]
    assert len(sheets) == 4 and len(covers) == 1
    cover = covers[0]
    assert cover.box[4] < 0
    hole = (cover.box[0], cover.box[1], cover.box[2], cover.box[3])
    for sheet in sheets:
        assert not (
            min(sheet.box[1], hole[1]) - max(sheet.box[0], hole[0]) > 1e-9
            and min(sheet.box[3], hole[3]) - max(sheet.box[2], hole[2]) > 1e-9
        )


def test_room_wall_needs_a_floor_seen_from_above(tmp_path):
    path = tmp_path / "build-ups.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "palette": {"concrete": [0.5, 0.5, 0.5]},
                "build_ups": {
                    "SWP-TEST": {
                        "orientation": "vertical",
                        "room_wall": {"material": "concrete", "thickness": 0.1, "height": 0.4},
                        "parts": [{"kind": "layer", "material": "concrete", "thickness": 0.2, "defining": True}],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="room_wall needs"):
        ps.load_build_ups(path)


def test_studs_mark_only_members_as_defining():
    section = SECTIONS["SWP-TIMBER-FRAME"]
    stud_part = 1
    roles = {p.role for p in section.pieces if p.guid in section.defining}
    assert roles == {"member"}
    assert any(p.role == "infill" and p.part_index == stud_part for p in section.pieces)


def test_horizontal_orientation_stacks_along_z():
    recipe = {
        "orientation": "horizontal",
        "parts": [
            {"kind": "layer", "material": "gypsum", "thickness": 0.02},
            {"kind": "layer", "material": "concrete", "thickness": 0.25, "defining": True},
        ],
    }
    section = ps.generate_product_section("TEST", recipe, DATA["palette"])
    top, slab = sorted(
        section.ifc_file.by_type("IfcBuildingElementProxy"),
        key=lambda p: -p.ObjectPlacement.RelativePlacement.Location.Coordinates[2],
    )
    assert top.ObjectPlacement.RelativePlacement.Location.Coordinates[2] == pytest.approx(0.25)
    assert slab.GlobalId in section.defining


def test_gap_leaves_space_and_brackets_cross_it():
    recipe = {
        "orientation": "horizontal",
        "parts": [
            {"kind": "layer", "material": "panel", "thickness": 0.04, "defining": True},
            {"kind": "gap", "thickness": 0.10},
            {"kind": "brackets", "material": "steel", "thickness": 0.10, "width": 0.05, "spacing": 0.6},
            {"kind": "layer", "material": "concrete", "thickness": 0.20},
        ],
    }
    section = ps.generate_product_section("TEST", recipe, DATA["palette"])
    assert not [p for p in section.pieces if p.part_index == 1]
    brackets = [p for p in section.pieces if p.part_index == 2]
    assert brackets and all(p.box[5] - p.box[4] == pytest.approx(0.10) for p in brackets)


def test_along_u_turns_members_lengthwise():
    recipe = {
        "orientation": "horizontal",
        "parts": [{"kind": "studs", "material": "timber", "thickness": 0.03, "width": 0.05, "spacing": 0.3, "along": "u", "defining": True}],
    }
    section = ps.generate_product_section("TEST", recipe, DATA["palette"])
    for piece in section.pieces:
        u0, u1, v0, v1, _, _ = piece.box
        assert u1 - u0 == pytest.approx(ps.PIECE_LENGTH_HORIZONTAL)
        assert v1 - v0 <= 0.05 + 1e-9


def test_ceiling_is_seen_from_below_with_covering_at_the_bottom():
    section = SECTIONS["CCP-GYPSUM-DIRECT"]
    assert section.camera_direction and section.camera_direction[2] < 0
    lowest = min(
        section.ifc_file.by_type("IfcBuildingElementProxy"),
        key=lambda p: p.ObjectPlacement.RelativePlacement.Location.Coordinates[2],
    )
    assert lowest.GlobalId in section.defining


def test_view_below_needs_horizontal(tmp_path):
    path = tmp_path / "build-ups.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "palette": {"concrete": [0.5, 0.5, 0.5]},
                "build_ups": {
                    "SWP-TEST": {
                        "orientation": "vertical",
                        "view": "below",
                        "parts": [{"kind": "layer", "material": "concrete", "thickness": 0.2, "defining": True}],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="view below needs orientation horizontal"):
        ps.load_build_ups(path)


# ── Attach and runner ────────────────────────────────────────────────────────


def test_attach_links_picture_on_the_sheet(tmp_path, monkeypatch):
    products, images = tmp_path / "products", tmp_path / "images"
    products.mkdir()
    sheet = products / "swp-test.yaml"
    sheet.write_text("id: pragmaticbim:product/swp-test\ntender_text:\n  de: Text\n", encoding="utf-8")
    png, tif = tmp_path / "a.png", tmp_path / "a-print.tif"
    png.write_bytes(b"png")
    tif.write_bytes(b"tif")
    monkeypatch.setattr(attach, "PRODUCTS_DIR", products)
    monkeypatch.setattr(attach, "MEDIA_IMAGES_DIR", images)

    for _ in range(2):
        attach.attach_preview_to_product(code="SWP-TEST", png_path=png, print_path=tif)

    data = yaml.safe_load(sheet.read_text(encoding="utf-8"))
    assert data["picture_link"] == "product-swp-test.png"
    assert data["picture_print_link"] == "product-swp-test-print.tif"
    assert data["tender_text"] == {"de": "Text"}
    assert sheet.read_text(encoding="utf-8").count("picture_link") == 1
    assert (images / "product-swp-test.png").is_file() and (images / "product-swp-test-print.tif").is_file()


def test_runner_rejects_unknown_product(tmp_path, capsys):
    assert runner.main(["--only-product", "SWP-GIBT-ES-NICHT", "--output-dir", str(tmp_path)]) == 1
    assert "No build-up recipe" in capsys.readouterr().err


def test_render_smoke(tmp_path):
    pytest.importorskip("pyrender")
    section = SECTIONS["SWP-ORTBETON"]
    png, tif = tmp_path / "p.png", tmp_path / "p-print.tif"
    try:
        ps.render_product_section(section, png, tif)
    except Exception as exc:  # no EGL / GPU context on this machine
        pytest.skip(f"headless render unavailable: {exc}")
    assert png.stat().st_size > 0 and tif.stat().st_size > 0
