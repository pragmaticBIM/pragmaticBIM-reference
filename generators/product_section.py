"""Stepped 3D cutaway pictures of product build-ups (``products/_build-ups.yaml``).

Each recipe becomes a short wall (or slab) piece. Parts are listed from the
camera side inwards; every part nearer the camera is cut back by one step at
the top and at the camera-near end, so each layer shows a strip. The defining
part renders orange, all others in their palette grey. The IFC stays in
memory as render input; only the PNG and print TIFF are published.
"""

from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ifcopenshell
import yaml

from generators.base import create_project_shell
from generators.parts import add_extruded_product, rect_polyline

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_UPS_PATH = REPO_ROOT / "products" / "_build-ups.yaml"

# Must equal render.isometric._ACCENT_SOLID (checked in tests).
ACCENT = (1.0, 0.45, 0.1, 1.0)

PIECE_LENGTH = 1.2
PIECE_HEIGHT = 1.0
# Horizontal build-ups step along the length only, so the piece is longer.
PIECE_LENGTH_HORIZONTAL = 1.6
MAX_STEP = 0.15
# Total cut-back of the camera-side part, shared out over the steps.
MAX_TOTAL_CUT = 0.6
DOUBLE_POST_GAP = 0.0
MIN_PIECE = 0.005
# Thinner sheets put both outlines into one heavy black line at catalog size.
MIN_DRAWN_SHEET = 0.02

KINDS = {"layer", "blocks", "studs", "grid", "brackets", "gap"}
ORIENTATIONS = {"vertical", "horizontal"}
VIEWS = {"above", "below"}
DEFINING = {True, "members", "infill"}
REQUIRED_KEYS = {
    "layer": ("thickness",),
    "blocks": ("thickness", "unit_length", "unit_height", "joint"),
    "studs": ("thickness", "width", "spacing"),
    "grid": ("thickness", "width", "spacing", "rail_spacing"),
    "brackets": ("thickness", "width", "spacing"),
    "gap": ("thickness",),
}
# Eye offsets for render_isometric; "below" looks up at ceilings.
CAMERA_DIRECTIONS = {"above": None, "below": (1.0, 1.0, -0.8)}


@dataclass
class Piece:
    guid: str
    part_index: int
    role: str  # sheet | unit | member | infill
    box: tuple[float, float, float, float, float, float]  # local u0, u1, v0, v1, w0, w1


@dataclass
class ProductSection:
    code: str
    ifc_file: ifcopenshell.file
    camera_direction: tuple[float, float, float] | None = None
    colors: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    defining: set[str] = field(default_factory=set)
    pieces: list[Piece] = field(default_factory=list)


def load_build_ups(path: Path = BUILD_UPS_PATH) -> dict[str, Any]:
    """Read and validate the recipe file. Returns ``{"palette": ..., "build_ups": ...}``."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    palette = data.get("palette") or {}
    build_ups = data.get("build_ups") or {}
    for name, rgb in palette.items():
        if len(rgb) != 3 or not all(0.0 <= float(c) <= 1.0 for c in rgb):
            raise ValueError(f"palette {name}: expected three values between 0 and 1")
    for code, recipe in build_ups.items():
        _validate_recipe(code, recipe, palette)
    return {"palette": palette, "build_ups": build_ups}


def _validate_recipe(code: str, recipe: dict, palette: dict) -> None:
    if recipe.get("orientation") not in ORIENTATIONS:
        raise ValueError(f"{code}: orientation must be one of {sorted(ORIENTATIONS)}")
    if recipe.get("view", "above") not in VIEWS:
        raise ValueError(f"{code}: view must be one of {sorted(VIEWS)}")
    if recipe.get("view", "above") == "below" and recipe["orientation"] != "horizontal":
        raise ValueError(f"{code}: view below needs orientation horizontal")
    parts = recipe.get("parts") or []
    if not parts:
        raise ValueError(f"{code}: no parts")
    if not any(part.get("defining") for part in parts):
        raise ValueError(f"{code}: no part is marked defining")
    for index, part in enumerate(parts):
        where = f"{code} part {index}"
        kind = part.get("kind")
        if kind not in KINDS:
            raise ValueError(f"{where}: kind must be one of {sorted(KINDS)}")
        for key in ("material", "infill"):
            if key in part and part[key] not in palette:
                raise ValueError(f"{where}: {key} {part[key]!r} is not in the palette")
        if kind == "gap":
            if "material" in part or part.get("defining"):
                raise ValueError(f"{where}: a gap has no material and cannot be defining")
        elif "material" not in part:
            raise ValueError(f"{where}: material missing")
        if part.get("along", "v") not in ("u", "v"):
            raise ValueError(f"{where}: along must be u or v")
        for key in REQUIRED_KEYS[kind]:
            if float(part.get(key, 0)) <= 0:
                raise ValueError(f"{where}: {key} must be positive")
        if "plies" in part and int(part["plies"]) < 1:
            raise ValueError(f"{where}: plies must be at least 1")
        defining = part.get("defining", False)
        if defining and defining not in DEFINING:
            raise ValueError(f"{where}: defining must be true, members or infill")
        if defining == "infill" and "infill" not in part:
            raise ValueError(f"{where}: defining infill without an infill material")
        if kind == "grid" and "infill" in part:
            if not 0 < float(part.get("infill_thickness", 0)) <= float(part["thickness"]):
                raise ValueError(f"{where}: infill_thickness must be positive and within thickness")


def drawn_thickness(part: dict) -> float:
    """Part thickness in the picture: every sheet or ply at least ``MIN_DRAWN_SHEET``."""
    plies = int(part.get("plies", 1))
    return max(float(part["thickness"]) / plies, MIN_DRAWN_SHEET) * plies


def _step(count: int) -> float:
    return 0.0 if count < 2 else min(MAX_STEP, MAX_TOTAL_CUT / (count - 1))


def _clip(a0: float, a1: float, limit: float) -> tuple[float, float] | None:
    lo, hi = max(0.0, a0), min(limit, a1)
    return (lo, hi) if hi - lo > MIN_PIECE else None


def _layer_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    plies = int(part.get("plies", 1))
    ply = float(part["thickness"]) / plies
    return [("sheet", (0.0, u_max, 0.0, v_max, w0 + i * ply, w0 + (i + 1) * ply)) for i in range(plies)]


def _block_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    length, height, joint = (float(part[k]) for k in ("unit_length", "unit_height", "joint"))
    w1 = w0 + float(part["thickness"])
    pieces = []
    course = 0
    v = 0.0
    while v < v_max - MIN_PIECE:
        v_range = _clip(v, v + height - joint, v_max)
        u = -(length / 2.0) * (course % 2)
        while v_range and u < u_max - MIN_PIECE:
            u_range = _clip(u, u + length - joint, u_max)
            if u_range:
                pieces.append(("unit", (*u_range, *v_range, w0, w1)))
            u += length
        v += height
        course += 1
    return pieces


def _post_ranges(u: float, width: float, double: bool) -> list[tuple[float, float]]:
    if not double:
        return [(u, u + width)]
    half = (width - DOUBLE_POST_GAP) / 2.0
    return [(u, u + half), (u + half + DOUBLE_POST_GAP, u + width)]


def _stud_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    width, spacing = float(part["width"]), float(part["spacing"])
    w1 = w0 + float(part["thickness"])
    pieces = []
    u = 0.0
    while u < u_max - MIN_PIECE:
        stud = _clip(u, u + width, u_max)
        if stud:
            pieces.append(("member", (*stud, 0.0, v_max, w0, w1)))
        if "infill" in part:
            gap = _clip(u + width, u + spacing, u_max)
            if gap:
                pieces.append(("infill", (*gap, 0.0, v_max, w0, w1)))
        u += spacing
    return pieces


def _grid_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    width, spacing, rail_spacing = (float(part[k]) for k in ("width", "spacing", "rail_spacing"))
    thickness = float(part["thickness"])
    w1 = w0 + thickness
    double = bool(part.get("double_posts"))
    pieces = []
    posts = []
    u = 0.0
    while u < u_max - MIN_PIECE:
        posts.append(u)
        for post in _post_ranges(u, width, double):
            clipped = _clip(*post, u_max)
            if clipped:
                pieces.append(("member", (*clipped, 0.0, v_max, w0, w1)))
        u += spacing
    for post_u in posts:
        cell_u = _clip(post_u + width, post_u + spacing, u_max)
        if not cell_u:
            continue
        v = 0.0
        while v < v_max - MIN_PIECE:
            rail = _clip(v, v + width, v_max)
            if rail:
                pieces.append(("member", (*cell_u, *rail, w0, w1)))
            pane = _clip(v + width, v + rail_spacing, v_max)
            if pane and "infill" in part:
                inset = (thickness - float(part["infill_thickness"])) / 2.0
                pieces.append(("infill", (*cell_u, *pane, w0 + inset, w1 - inset)))
            v += rail_spacing
    return pieces


def _bracket_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    width, spacing = float(part["width"]), float(part["spacing"])
    spacing_v = float(part.get("spacing_v", spacing))
    w1 = w0 + float(part["thickness"])
    pieces = []
    u = float(part.get("offset", (spacing - width) / 2.0))
    while u < u_max - MIN_PIECE:
        v = float(part.get("offset", (spacing_v - width) / 2.0))
        while v < v_max - MIN_PIECE:
            u_range, v_range = _clip(u, u + width, u_max), _clip(v, v + width, v_max)
            if u_range and v_range:
                pieces.append(("member", (*u_range, *v_range, w0, w1)))
            v += spacing_v
        u += spacing
    return pieces


def _gap_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    return []


_PIECE_BUILDERS = {
    "layer": _layer_pieces,
    "blocks": _block_pieces,
    "studs": _stud_pieces,
    "grid": _grid_pieces,
    "brackets": _bracket_pieces,
    "gap": _gap_pieces,
}


def _part_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    """Pieces of one part; ``along: u`` turns the pattern so members run along u."""
    build = _PIECE_BUILDERS[part["kind"]]
    if part.get("along", "v") == "v":
        return build(part, u_max, v_max, w0)
    return [(role, (v0, v1, u0, u1, b0, b1)) for role, (u0, u1, v0, v1, b0, b1) in build(part, v_max, u_max, w0)]


def _is_defining(part: dict, role: str) -> bool:
    defining = part.get("defining", False)
    if defining is True:
        return True
    if defining == "members":
        return role != "infill"
    if defining == "infill":
        return role == "infill"
    return False


def generate_product_section(
    code: str,
    recipe: dict,
    palette: dict[str, list[float]],
) -> ProductSection:
    """Build the cutaway IFC for one recipe with one proxy per sheet, unit, member or infill."""
    ifc_file, _project, _site, _building, storey, body_context = create_project_shell(
        f"Product build-up {code}"
    )
    view = recipe.get("view", "above")
    section = ProductSection(code=code, ifc_file=ifc_file, camera_direction=CAMERA_DIRECTIONS[view])
    parts = [{**part, "thickness": drawn_thickness(part)} for part in recipe["parts"]]
    depth = sum(float(part["thickness"]) for part in parts)
    step = _step(len(parts))
    vertical = recipe["orientation"] == "vertical"

    w0 = 0.0
    for index, part in enumerate(parts):
        cut = step * (len(parts) - 1 - index)
        if vertical:
            u_max, v_max = PIECE_LENGTH - cut, PIECE_HEIGHT - cut
        else:
            u_max, v_max = PIECE_LENGTH_HORIZONTAL - cut, PIECE_HEIGHT
        for role, box in _part_pieces(part, u_max, v_max, w0):
            u0, u1, v0, v1, b0, b1 = box
            # The camera looks from +X+Y (+Z above, -Z below): the camera-side part
            # sits at the camera end of the depth axis.
            if vertical:
                polyline = rect_polyline(u0, depth - b1, u1, depth - b0)
                z_bottom, height = v0, v1 - v0
            elif view == "below":
                polyline = rect_polyline(u0, v0, u1, v1)
                z_bottom, height = b0, b1 - b0
            else:
                polyline = rect_polyline(u0, v0, u1, v1)
                z_bottom, height = depth - b1, b1 - b0
            material = part["infill"] if role == "infill" else part["material"]
            product = add_extruded_product(
                ifc_file,
                ifc_class="IfcBuildingElementProxy",
                name=f"{code} {index} {role} {material}",
                body_context=body_context,
                storey=storey,
                polyline=polyline,
                thickness=height,
                z_bottom=z_bottom,
            )
            guid = product.GlobalId
            section.pieces.append(Piece(guid=guid, part_index=index, role=role, box=box))
            if _is_defining(part, role):
                section.defining.add(guid)
                section.colors[guid] = ACCENT
            else:
                section.colors[guid] = (*(float(c) for c in palette[material]), 1.0)
        w0 += float(part["thickness"])
    return section


def picture_name(code: str) -> str:
    return f"product-{code.lower()}.png"


def render_product_section(section: ProductSection, png_path: Path, print_path: Path) -> None:
    """Catalog PNG (watermark, no engraving) and clean print TIFF."""
    from render.isometric import render_isometric
    from render.print_raster import PRINT_DPI, PRINT_RESOLUTION

    kwargs = dict(
        primary_guids=set(section.colors),
        primary_colors=section.colors,
        color_flooring=False,
        tight_edges=True,
        camera_direction=section.camera_direction,
    )
    render_isometric(section.ifc_file, png_path, engrave=False, watermark=True, **kwargs)
    render_isometric(
        section.ifc_file,
        print_path,
        resolution=PRINT_RESOLUTION,
        engrave=False,
        watermark=False,
        dpi=PRINT_DPI,
        **kwargs,
    )


def run_products(
    output_dir: Path,
    *,
    only: str | None = None,
    attach: bool = True,
) -> tuple[int, int, list[str]]:
    """Render every recipe (or ``only``) to ``output_dir`` and, with ``attach``, link it on the sheet."""
    from catalog.attach import attach_preview_to_product

    data = load_build_ups()
    output_dir.mkdir(parents=True, exist_ok=True)
    succeeded = 0
    failed = 0
    failed_ids: list[str] = []
    for code, recipe in data["build_ups"].items():
        if only and code.upper() != only.upper():
            continue
        try:
            section = generate_product_section(code, recipe, data["palette"])
            png_path = output_dir / picture_name(code)
            print_path = png_path.with_name(png_path.stem + "-print.tif")
            render_product_section(section, png_path, print_path)
            if attach:
                attach_preview_to_product(code=code, png_path=png_path, print_path=print_path)
            print(f"OK  {code} -> {png_path.name}, {print_path.name}")
            succeeded += 1
        except Exception as exc:
            failed += 1
            failed_ids.append(code)
            print(f"FAIL {code}: {exc}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
    return succeeded, failed, failed_ids
