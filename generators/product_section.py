"""Stepped 3D cutaway pictures of product build-ups (``products/_build-ups.yaml``).

Each recipe becomes a short wall (or slab) piece. Parts are listed from the
camera side inwards; every part nearer the camera is cut back by one step at
the top and at the camera-near end, so each layer shows a strip. The defining
part renders orange, all others in their palette grey. The IFC stays in
memory as render input; only the PNG and print TIFF are published.
"""

from __future__ import annotations

import math
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ifcopenshell
import numpy as np
import yaml
from ifcopenshell.api.geometry import assign_representation
from ifcopenshell.api.root import create_entity
from ifcopenshell.api.spatial import assign_container
from shapely.geometry import Polygon, box as shapely_box
from shapely.ops import unary_union

from generators.base import create_project_shell
from generators.parts import (
    add_extruded_product,
    create_body_representation,
    create_oriented_extruded_solid,
    rect_polyline,
)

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
# Membranes are meant to read as a line.
MIN_DRAWN_MEMBRANE = 0.004
THIN_MATERIALS = {"membrane"}
# Drawn wall of hollow steel profiles and folded sheets.
DEFAULT_SHEET = 0.006
# The renderer draws an edge where faces meet at more than 15 degrees.
CIRCLE_SEGMENTS = 32
# The concrete of a composite deck stops short so the profiled sheet shows.
DECK_SETBACK = 0.25

KINDS = {"layer", "blocks", "studs", "grid", "brackets", "gap", "vault", "deck", "seams"}
ORIENTATIONS = {"vertical", "horizontal"}
VIEWS = {"above", "below"}
DEFINING = {True, "members", "infill"}
PROFILES = {"solid", "c", "box"}
REQUIRED_KEYS = {
    "layer": ("thickness",),
    "blocks": ("thickness", "unit_length", "unit_height", "joint"),
    "studs": ("thickness", "width", "spacing"),
    "grid": ("thickness", "width", "spacing", "rail_spacing"),
    "brackets": ("thickness", "width", "spacing"),
    "gap": ("thickness",),
    "vault": ("thickness", "width", "spacing", "shell", "rise"),
    "deck": ("thickness", "pitch", "rib_depth", "rib_width"),
    "seams": ("thickness", "pitch"),
}
# Roles that stay grey even when the whole part is defining.
SECONDARY_ROLES = {"fill", "pipe", "context"}
# Eye offsets for render_isometric; "below" looks up at ceilings.
CAMERA_DIRECTIONS = {"above": None, "below": (1.0, 1.0, -0.8)}


@dataclass
class Shape:
    """Profile in the (``axis``, w) plane, extruded along the other face axis from ``c0`` to ``c1``."""

    axis: str  # u | v
    polygon: list[tuple[float, float]]
    c0: float
    c1: float

    def turned(self) -> Shape:
        return Shape("v" if self.axis == "u" else "u", self.polygon, self.c0, self.c1)

    def bounds(self) -> tuple[float, float, float, float, float, float]:
        a = [p[0] for p in self.polygon]
        w = [p[1] for p in self.polygon]
        if self.axis == "u":
            return (min(a), max(a), self.c0, self.c1, min(w), max(w))
        return (self.c0, self.c1, min(a), max(a), min(w), max(w))


@dataclass
class Piece:
    guid: str
    part_index: int  # -1 for context outside the build-up (room wall, skirting)
    role: str  # sheet | unit | member | infill | fill | pipe | context
    box: tuple[float, float, float, float, float, float]  # local u0, u1, v0, v1, w0, w1
    shape: Shape | None = None  # non-box pieces; ``box`` is then their bounding box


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
    room_wall = recipe.get("room_wall")
    if room_wall:
        if recipe["orientation"] != "horizontal" or recipe.get("view", "above") != "above":
            raise ValueError(f"{code}: room_wall needs a horizontal build-up seen from above")
        for item in (room_wall, room_wall.get("skirting") or {}):
            if item and item.get("material") not in palette:
                raise ValueError(f"{code}: room_wall material {item.get('material')!r} is not in the palette")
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
        for key in ("material", "infill", "beams", "fill"):
            if key in part and part[key] not in palette:
                raise ValueError(f"{where}: {key} {part[key]!r} is not in the palette")
        if part.get("profile", "solid") not in PROFILES:
            raise ValueError(f"{where}: profile must be one of {sorted(PROFILES)}")
        if "pipes" in part:
            pipes = part["pipes"]
            if pipes.get("material") not in palette:
                raise ValueError(f"{where}: pipes material {pipes.get('material')!r} is not in the palette")
            if not 0 < float(pipes.get("diameter", 0)) <= float(part["thickness"]):
                raise ValueError(f"{where}: pipes diameter must be positive and within thickness")
            if float(pipes.get("spacing", 0)) <= float(pipes["diameter"]):
                raise ValueError(f"{where}: pipes spacing must exceed the diameter")
        if kind == "vault" and float(part["shell"]) + float(part["rise"]) >= float(part["thickness"]):
            raise ValueError(f"{where}: shell plus rise must stay within thickness")
        if kind == "deck" and float(part["rib_depth"]) >= float(part["thickness"]):
            raise ValueError(f"{where}: rib_depth must stay within thickness")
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
    """Part thickness in the picture: every sheet or ply at least ``MIN_DRAWN_SHEET``
    (``MIN_DRAWN_MEMBRANE`` for membranes)."""
    plies = int(part.get("plies", 1))
    minimum = MIN_DRAWN_MEMBRANE if part.get("material") in THIN_MATERIALS else MIN_DRAWN_SHEET
    return max(float(part["thickness"]) / plies, minimum) * plies


def _step(count: int) -> float:
    return 0.0 if count < 2 else min(MAX_STEP, MAX_TOTAL_CUT / (count - 1))


def _clip(a0: float, a1: float, limit: float) -> tuple[float, float] | None:
    lo, hi = max(0.0, a0), min(limit, a1)
    return (lo, hi) if hi - lo > MIN_PIECE else None


def _circle(center_a: float, center_w: float, radius: float) -> list[tuple[float, float]]:
    return [
        (center_a + radius * math.cos(2 * math.pi * i / CIRCLE_SEGMENTS),
         center_w + radius * math.sin(2 * math.pi * i / CIRCLE_SEGMENTS))
        for i in range(CIRCLE_SEGMENTS)
    ]


def _layer_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    """Sheets; ``boards`` splits each ply into boards turning 90 degrees from ply to ply."""
    plies = int(part.get("plies", 1))
    ply = float(part["thickness"]) / plies
    board = float(part.get("boards", 0))
    pieces: list[tuple] = []
    for i in range(plies):
        b0, b1 = w0 + i * ply, w0 + (i + 1) * ply
        if not board:
            pieces.append(("sheet", (0.0, u_max, 0.0, v_max, b0, b1)))
            continue
        across, limit = (u_max, v_max) if i % 2 == 0 else (v_max, u_max)
        a = 0.0
        while a < across - MIN_PIECE:
            a_range = _clip(a, a + board, across)
            if a_range:
                if i % 2 == 0:
                    pieces.append(("unit", (*a_range, 0.0, limit, b0, b1)))
                else:
                    pieces.append(("unit", (0.0, limit, *a_range, b0, b1)))
            a += board
    if "pipes" in part:
        pieces.extend(_pipe_pieces(part["pipes"], u_max, v_max, w0 + float(part["thickness"])))
    return pieces


def _pipe_pieces(pipes: dict, u_max: float, v_max: float, w1: float) -> list[tuple]:
    """Round pipes on the bottom of the layer, running along u and sticking out past its end."""
    radius = float(pipes["diameter"]) / 2.0
    spacing = float(pipes["spacing"])
    end = u_max + float(pipes.get("protrude", 0.0))
    pieces = []
    v = spacing / 2.0
    while v + radius < v_max:
        shape = Shape("v", _circle(v, w1 - radius, radius), 0.0, end)
        pieces.append(("pipe", shape.bounds(), shape))
        v += spacing
    return pieces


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


def _profile_boxes(u: float, width: float, w0: float, w1: float, t: float, profile: str, web_right: bool) -> list[tuple]:
    """Sheet-metal walls of one hollow stud in the (u, w) plane as (u0, u1, w0, w1)."""
    if profile == "box":
        return [(u, u + t, w0, w1), (u + width - t, u + width, w0, w1),
                (u + t, u + width - t, w0, w0 + t), (u + t, u + width - t, w1 - t, w1)]
    web = (u + width - t, u + width) if web_right else (u, u + t)
    flanges = (u, u + width - t) if web_right else (u + t, u + width)
    return [(*web, w0, w1), (*flanges, w0, w0 + t), (*flanges, w1 - t, w1)]


def _hollow_stud_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    """C or box studs (``pair``: two C back to back); ``infill`` fills the bays and the hollows."""
    width, spacing = float(part["width"]), float(part["spacing"])
    t = float(part.get("sheet", DEFAULT_SHEET))
    profile = part["profile"]
    pair = bool(part.get("pair"))
    w1 = w0 + float(part["thickness"])
    member_width = 2 * width if pair else width
    u = float(part.get("offset", 0.0))
    while u - spacing > -member_width:
        u -= spacing
    walls: list[tuple] = []
    while u < u_max - MIN_PIECE:
        if pair:
            walls += _profile_boxes(u, width, w0, w1, t, profile, web_right=True)
            walls += _profile_boxes(u + width, width, w0, w1, t, profile, web_right=False)
        else:
            walls += _profile_boxes(u, width, w0, w1, t, profile, web_right=False)
        u += spacing
    pieces: list[tuple] = []
    clipped = []
    for u0, u1, b0, b1 in walls:
        u_range = _clip(u0, u1, u_max)
        if u_range:
            pieces.append(("member", (*u_range, 0.0, v_max, b0, b1)))
            clipped.append(shapely_box(u_range[0], b0, u_range[1], b1))
    if "infill" in part:
        rest = shapely_box(0.0, w0, u_max, w1).difference(unary_union(clipped))
        for polygon in getattr(rest, "geoms", [rest]):
            if polygon.area < MIN_PIECE * MIN_PIECE:
                continue
            shape = Shape("u", _outline(polygon), 0.0, v_max)
            pieces.append(("infill", shape.bounds(), shape))
    return pieces


def _stud_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    if part.get("profile", "solid") != "solid":
        return _hollow_stud_pieces(part, u_max, v_max, w0)
    width, spacing = float(part["width"]), float(part["spacing"])
    w1 = w0 + float(part["thickness"])
    pieces = []
    u = float(part.get("offset", 0.0))
    while u - spacing > -width:
        u -= spacing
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


def _arc(a0: float, a1: float, w_spring: float, rise: float) -> list[tuple[float, float]]:
    """Segmental arch from ``a0`` to ``a1`` springing at ``w_spring``, crown ``rise`` towards w0."""
    half = (a1 - a0) / 2.0
    rise = min(rise, half)
    radius = (half * half + rise * rise) / (2.0 * rise)
    centre_w = w_spring - rise + radius
    sweep = math.asin(half / radius)
    steps = max(4, math.ceil(2 * sweep / math.radians(10.0)))
    points = []
    for i in range(steps + 1):
        angle = -sweep + 2 * sweep * i / steps
        points.append((a0 + half + radius * math.sin(angle), centre_w - radius * math.cos(angle)))
    return points


def _vault_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    """Beams every ``spacing`` with a ``material`` vault between them and ``fill`` on top."""
    width, spacing = float(part["width"]), float(part["spacing"])
    shell, rise = float(part["shell"]), float(part["rise"])
    w1 = w0 + float(part["thickness"])
    w_spring = w1 - float(part.get("spring", 0.02))
    pieces: list[tuple] = []
    u = 0.0
    while u < u_max - MIN_PIECE:
        beam = _clip(u, u + width, u_max)
        if beam:
            pieces.append(("member", (*beam, 0.0, v_max, w0, w1)))
        a0, a1 = u + width, min(u + spacing, u_max)
        if a1 - a0 > 4 * shell:
            intrados = _arc(a0, a1, w_spring, rise * (a1 - a0) / (spacing - width))
            extrados = [(a, w - shell) for a, w in intrados]
            vault = Shape("u", extrados + intrados[::-1], 0.0, v_max)
            pieces.append(("unit", vault.bounds(), vault))
            if "fill" in part:
                fill = Shape("u", [(a0, w0), (a1, w0)] + extrados[::-1], 0.0, v_max)
                pieces.append(("fill", fill.bounds(), fill))
        u += spacing
    return pieces


def _outline(polygon: Polygon) -> list[tuple[float, float]]:
    return [(float(a), float(b)) for a, b in polygon.simplify(1e-9).exterior.coords[:-1]]


def _deck_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    """Trapezoidal steel sheet (``material``) under ``infill`` concrete; ribs run along v."""
    sheet = float(part.get("sheet", DEFAULT_SHEET))
    pitch, rib_width = float(part["pitch"]), float(part["rib_width"])
    top_width = float(part.get("top_width", rib_width))
    slope = (pitch - top_width - rib_width) / 2.0
    w1 = w0 + float(part["thickness"])
    w_low = w1 - sheet
    w_high = w_low - float(part["rib_depth"])
    path: list[tuple[float, float]] = []
    start = -pitch
    while start < u_max + pitch:
        path += [(start, w_high), (start + top_width / 2, w_high), (start + top_width / 2 + slope, w_low),
                 (start + top_width / 2 + slope + rib_width, w_low), (start + pitch - top_width / 2, w_high)]
        start += pitch
    frame = shapely_box(0.0, w0, u_max, w1)
    below = Polygon(path + [(path[-1][0], w1 + 1.0), (path[0][0], w1 + 1.0)])
    band = Polygon(path + [(a, w + sheet) for a, w in path[::-1]])
    steel = Shape("u", _outline(band.intersection(frame)), 0.0, v_max)
    pieces: list[tuple] = [("member", steel.bounds(), steel)]
    if "infill" in part:
        concrete = Shape("u", _outline(frame.difference(below)), 0.0, v_max - DECK_SETBACK)
        pieces.append(("infill", concrete.bounds(), concrete))
    return pieces


def _seam_pan(a: float, b: float, w1: float, height: float, t: float, seam: bool) -> list[tuple[float, float]]:
    """One folded pan: left upstand, flat back, and (``seam``) a right upstand folded over the next pan's."""
    def y(h: float) -> float:
        return w1 - h

    if not seam:
        return [(a, y(height)), (a + t, y(height)), (a + t, y(t)), (b, y(t)), (b, y(0.0)), (a, y(0.0))]
    drop = height / 2.0
    return [
        (a, y(height)), (a + t, y(height)), (a + t, y(t)), (b - t, y(t)), (b - t, y(height + t)),
        (b + 2 * t, y(height + t)), (b + 2 * t, y(height - drop)), (b + t, y(height - drop)),
        (b + t, y(height)), (b, y(height)), (b, y(0.0)), (a, y(0.0)),
    ]


def _seam_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple]:
    """Standing-seam sheets ``pitch`` wide, each folded over its neighbour's upstand."""
    pitch = float(part["pitch"])
    t = float(part.get("sheet", DEFAULT_SHEET))
    w1 = w0 + float(part["thickness"])
    height = float(part["thickness"]) - t
    pieces: list[tuple] = []
    a = 0.0
    while a < u_max - 4 * t:
        b = a + pitch
        seam = b + 2 * t <= u_max
        shape = Shape("u", _seam_pan(a, b if seam else u_max, w1, height, t, seam), 0.0, v_max)
        pieces.append(("unit", shape.bounds(), shape))
        a = b
    return pieces


_PIECE_BUILDERS = {
    "layer": _layer_pieces,
    "blocks": _block_pieces,
    "studs": _stud_pieces,
    "grid": _grid_pieces,
    "brackets": _bracket_pieces,
    "gap": _gap_pieces,
    "vault": _vault_pieces,
    "deck": _deck_pieces,
    "seams": _seam_pieces,
}


def _part_pieces(part: dict, u_max: float, v_max: float, w0: float) -> list[tuple[str, tuple]]:
    """Pieces of one part; ``along: u`` turns the pattern so members run along u."""
    build = _PIECE_BUILDERS[part["kind"]]
    if part.get("along", "v") == "v":
        return [(*piece, None)[:3] for piece in build(part, u_max, v_max, w0)]
    turned = []
    for role, (u0, u1, v0, v1, b0, b1), *shape in build(part, v_max, u_max, w0):
        turned.append((role, (v0, v1, u0, u1, b0, b1), shape[0].turned() if shape else None))
    return turned


def _is_defining(part: dict, role: str) -> bool:
    if role == "pipe":
        return bool(part["pipes"].get("defining"))
    defining = part.get("defining", False)
    if defining is True:
        return role not in SECONDARY_ROLES
    if defining == "members":
        return role not in SECONDARY_ROLES | {"infill"}
    if defining == "infill":
        return role == "infill"
    return False


def _role_material(part: dict, role: str) -> str:
    if role == "infill":
        return part["infill"]
    if role == "fill":
        return part["fill"]
    if role == "pipe":
        return part["pipes"]["material"]
    if role == "member" and "beams" in part:
        return part["beams"]
    return part["material"]


def _local_to_world(orientation: str, view: str, depth: float):
    """Affine map from local (u, v, w) to world XYZ: offset and the three axis directions."""
    if orientation == "vertical":
        return np.array([0.0, depth, 0.0]), np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float)
    if view == "below":
        return np.zeros(3), np.eye(3)
    return np.array([0.0, 0.0, depth]), np.array([[1, 0, 0], [0, 1, 0], [0, 0, -1]], dtype=float)


def _add_shape_proxy(ifc_file, *, name: str, body_context, storey, shape: Shape, world) -> ifcopenshell.entity_instance:
    offset, axes = world  # rows of ``axes``: world directions of local u, v, w
    a_index, c_index = (0, 1) if shape.axis == "u" else (1, 0)
    local_origin = np.zeros(3)
    local_origin[c_index] = shape.c0
    ref, axis = axes[a_index], axes[c_index]
    sign = float(np.dot(axes[2], np.cross(axis, ref)))
    solid = create_oriented_extruded_solid(
        ifc_file,
        [(a, sign * w) for a, w in shape.polygon],
        shape.c1 - shape.c0,
        origin=tuple(offset + local_origin @ axes),
        axis=tuple(axis),
        ref_direction=tuple(ref),
    )
    product = create_entity(ifc_file, ifc_class="IfcBuildingElementProxy", name=name)
    assign_container(ifc_file, relating_structure=storey, products=[product])
    assign_representation(ifc_file, product=product, representation=create_body_representation(ifc_file, body_context, solid))
    return product


def _room_wall_pieces(room_wall: dict, top_u_max: float, depth: float) -> list[tuple[str, str, tuple]]:
    """Wall stub behind the floor build-up (v < 0) and a skirting board on the top layer."""
    thickness, height = float(room_wall["thickness"]), float(room_wall["height"])
    pieces = [("context", room_wall["material"], (0.0, PIECE_LENGTH_HORIZONTAL, -thickness, 0.0, -height, depth))]
    skirting = room_wall.get("skirting")
    if skirting:
        board = (0.0, top_u_max, 0.0, float(skirting["thickness"]), -float(skirting["height"]), 0.0)
        pieces.append(("context", skirting["material"], board))
    return pieces


def generate_product_section(
    code: str,
    recipe: dict,
    palette: dict[str, list[float]],
) -> ProductSection:
    """Build the cutaway IFC for one recipe with one proxy per sheet, unit, member, infill or shape."""
    ifc_file, _project, _site, _building, storey, body_context = create_project_shell(
        f"Product build-up {code}"
    )
    view = recipe.get("view", "above")
    section = ProductSection(code=code, ifc_file=ifc_file, camera_direction=CAMERA_DIRECTIONS[view])
    parts = [{**part, "thickness": drawn_thickness(part)} for part in recipe["parts"]]
    depth = sum(float(part["thickness"]) for part in parts)
    step = _step(len(parts))
    vertical = recipe["orientation"] == "vertical"
    world = _local_to_world(recipe["orientation"], view, depth)

    def add(index: int, role: str, material: str, box: tuple, shape: Shape | None, defining: bool) -> None:
        name = f"{code} {index} {role} {material}"
        if shape is not None:
            product = _add_shape_proxy(ifc_file, name=name, body_context=body_context, storey=storey, shape=shape, world=world)
        else:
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
            product = add_extruded_product(
                ifc_file,
                ifc_class="IfcBuildingElementProxy",
                name=name,
                body_context=body_context,
                storey=storey,
                polyline=polyline,
                thickness=height,
                z_bottom=z_bottom,
            )
        guid = product.GlobalId
        section.pieces.append(Piece(guid=guid, part_index=index, role=role, box=box, shape=shape))
        if defining:
            section.defining.add(guid)
            section.colors[guid] = ACCENT
        else:
            section.colors[guid] = (*(float(c) for c in palette[material]), 1.0)

    w0 = 0.0
    top_u_max = PIECE_LENGTH_HORIZONTAL
    for index, part in enumerate(parts):
        cut = step * (len(parts) - 1 - index)
        if vertical:
            u_max, v_max = PIECE_LENGTH - cut, PIECE_HEIGHT - cut
        else:
            u_max, v_max = PIECE_LENGTH_HORIZONTAL - cut, PIECE_HEIGHT
        if index == 0:
            top_u_max = u_max
        for role, box, shape in _part_pieces(part, u_max, v_max, w0):
            add(index, role, _role_material(part, role), box, shape, _is_defining(part, role))
        w0 += float(part["thickness"])
    if recipe.get("room_wall"):
        for role, material, box in _room_wall_pieces(recipe["room_wall"], top_u_max, depth):
            add(-1, role, material, box, None, False)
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
