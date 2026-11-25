"""Product build-up pictures: recipes, cutaway geometry, attaching and runner flags."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest
import yaml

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


# ── Recipes ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", sorted(DATA["build_ups"]))
def test_recipe_belongs_to_a_sheet(code):
    assert (REPO_ROOT / "products" / f"{code.lower()}.yaml").is_file()


def test_every_build_up_product_except_placeholders_has_a_recipe():
    families = ("swp", "ssp", "rcp", "fcp", "ccp", "wcp", "facp")
    sheets = {p.stem.upper() for family in families for p in (REPO_ROOT / "products").glob(f"{family}-*.yaml")}
    missing = sheets - {code.upper() for code in DATA["build_ups"]}
    assert missing == {"SWP-OTH", "SSP-OTH", "RCP-OTH", "FCP-OTH", "CCP-OTH", "WCP-OTH", "FACP-OTHER"}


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
            assert w0 - 1e-9 <= piece.box[4] < piece.box[5] <= w1 + 1e-9
        w0 = w1
    for a, b in combinations(section.pieces, 2):
        assert not _overlap(a.box, b.box), f"{code}: pieces of parts {a.part_index} and {b.part_index} overlap"


def test_camera_side_part_is_cut_back_furthest():
    section = SECTIONS["SWP-ORTBETON"]
    tops = [max(p.box[3] for p in section.pieces if p.part_index == i) for i in range(3)]
    ends = [max(p.box[1] for p in section.pieces if p.part_index == i) for i in range(3)]
    assert tops == sorted(tops) and tops[-1] == pytest.approx(ps.PIECE_HEIGHT)
    assert ends == sorted(ends) and ends[-1] == pytest.approx(ps.PIECE_LENGTH)


def test_thin_sheets_are_drawn_at_minimum_thickness():
    assert ps.drawn_thickness({"thickness": 0.0125, "plies": 2}) == pytest.approx(2 * ps.MIN_DRAWN_SHEET)
    assert ps.drawn_thickness({"thickness": 0.20}) == pytest.approx(0.20)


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
