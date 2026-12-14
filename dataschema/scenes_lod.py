"""Detail-level vignettes (hoch / mitte / tief) for arma-master-bestandsaufnahme.

One builder per element family; the three levels share context and framing so
they compare 1:1, only the accented element follows the Modellierungshinweis
of its level. Levels whose element is not modelled show it as a translucent
ghost volume. Openings are boolean differences so cut faces stay seamless.
"""

from __future__ import annotations

import math
from typing import Sequence

import ifcopenshell

from generators.mep_parts import box_solid, duct_solid, pipe_solid, vertical_cylinder_solid

from dataschema.geometry import frustum, prism, profile_x, profile_y
from dataschema.render import Card
from dataschema.scene import Scene

HOCH, MITTE, TIEF = "hoch", "mitte", "tief"
LEVELS = (HOCH, MITTE, TIEF)


def _rounded_rect(
    x0: float, y0: float, x1: float, y1: float, radius: float, segments: int = 5
) -> list[tuple[float, float]]:
    """Axis-aligned plan polygon with filleted corners."""
    r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    if r <= 0:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in (
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
        (x1 - r, y0 + r, 1.5 * math.pi, 2.0 * math.pi),
        (x1 - r, y1 - r, 0.0, 0.5 * math.pi),
        (x0 + r, y1 - r, 0.5 * math.pi, math.pi),
    ):
        for i in range(segments + 1):
            a = a0 + (a1 - a0) * i / segments
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _rounded_box(
    f: ifcopenshell.file,
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    radius: float,
    segments: int = 5,
) -> ifcopenshell.entity_instance:
    """Vertical prism with a rounded rectangular footprint."""
    return prism(f, _rounded_rect(x0, y0, x1, y1, radius, segments), z0, z1)


def _ellipse(
    cx: float, cy: float, rx: float, ry: float, segments: int = 20
) -> list[tuple[float, float]]:
    return [
        (cx + rx * math.cos(2.0 * math.pi * i / segments), cy + ry * math.sin(2.0 * math.pi * i / segments))
        for i in range(segments)
    ]


def _cut(f: ifcopenshell.file, solid: ifcopenshell.entity_instance, *cutters: ifcopenshell.entity_instance) -> ifcopenshell.entity_instance:
    for cutter in cutters:
        solid = f.create_entity("IfcBooleanResult", Operator="DIFFERENCE", FirstOperand=solid, SecondOperand=cutter)
    return solid


def _add(s: Scene, ifc_class: str, name: str, solids: Sequence[ifcopenshell.entity_instance], **kwargs) -> ifcopenshell.entity_instance:
    product = s.add(ifc_class, name, solids, **kwargs)
    if any(solid.is_a("IfcBooleanResult") for solid in solids):
        product.Representation.Representations[0].RepresentationType = "CSG"
    return product


def _ring(f: ifcopenshell.file, x0: float, z0: float, x1: float, z1: float, width: float, y0: float, y1: float) -> ifcopenshell.entity_instance:
    """Rectangular frame in the XZ plane, ``width`` wide, from ``y0`` to ``y1`` deep."""
    return _cut(f, box_solid(f, x0, y0, z0, x1, y1, z1), box_solid(f, x0 + width, y0 - 0.1, z0 + width, x1 - width, y1 + 0.1, z1 - width))


def _frame(f: ifcopenshell.file, x0: float, x1: float, top: float, width: float, y0: float, y1: float) -> ifcopenshell.entity_instance:
    """Door frame (two jambs and a head) standing on the floor."""
    return _cut(f, box_solid(f, x0, y0, 0.0, x1, y1, top), box_solid(f, x0 + width, y0 - 0.1, -0.1, x1 - width, y1 + 0.1, top - width))


def _floor(s: Scene, x0: float, y0: float, x1: float, y1: float, z: float = 0.0, *, dotted: bool = False, name: str = "Boden") -> None:
    s.add("IfcSlab", name, [box_solid(s.ifc_file, x0, y0, z - 0.25, x1, y1, z)], predefined_type="FLOOR", dotted=dotted)


def _back_walls(s: Scene, x1: float, y1: float, height: float, t: float = 0.2) -> None:
    """Walls along the far edges (y = 0 and x = 0) of a room from the origin to ``(x1, y1)``."""
    f = s.ifc_file
    s.add("IfcWall", "Rueckwand", [box_solid(f, -t, -t, 0.0, x1, 0.0, height)], predefined_type="SOLIDWALL")
    s.add("IfcWall", "Seitenwand", [box_solid(f, -t, 0.0, 0.0, 0.0, y1, height)], predefined_type="SOLIDWALL")


def _i_section(c: float, z0: float, width: float, height: float, web: float, flange: float) -> list[tuple[float, float]]:
    """I-section centred on ``c`` (horizontal) from ``z0`` to ``z0 + height``."""
    a, b, w = c - width / 2, c + width / 2, web / 2
    z1 = z0 + height
    return [
        (a, z0), (b, z0), (b, z0 + flange), (c + w, z0 + flange), (c + w, z1 - flange), (b, z1 - flange),
        (b, z1), (a, z1), (a, z1 - flange), (c - w, z1 - flange), (c - w, z0 + flange), (a, z0 + flange),
    ]


# ---------------------------------------------------------------------------
# Building envelope
# ---------------------------------------------------------------------------

WALL = "wand"


def walls(level: str) -> Scene:
    """hoch: profiled sweeps and V joint; mitte: rectangular ledge; tief: flat slab."""
    s = Scene.new("Waende")
    f = s.ifc_file
    length, t, h = 5.0, 0.25, 2.8
    _floor(s, -0.6, -0.6, length + 0.6, 2.0)
    if level == TIEF:
        s.add("IfcWall", "Wand", [box_solid(f, 0.0, 0.0, 0.0, length, t, h)], keys=(WALL,), predefined_type="SOLIDWALL")
        return s
    joint = 1.7
    if level == MITTE:
        # Detailstufe 1: profilings >5 cm as simplified rectangular profiles (Gesims / Leiste).
        depth = 0.08
        skirting = [(t, 0.0), (t + depth, 0.0), (t + depth, 0.12), (t, 0.12)]
        cornice = [(t, h - 0.15), (t + depth, h - 0.15), (t + depth, h), (t, h)]
        body = box_solid(f, 0.0, 0.0, 0.0, length, t, h)
        sweeps = [profile_x(f, skirting, 0.0, length), profile_x(f, cornice, 0.0, length)]
        _add(s, "IfcWall", "Wand", [body, *sweeps], keys=(WALL,), predefined_type="SOLIDWALL")
        return s
    groove = [(joint - 0.045, t + 0.01), (joint, t - 0.04), (joint + 0.045, t + 0.01)]
    skirting = [(t, 0.0), (t + 0.03, 0.0), (t + 0.03, 0.08), (t + 0.012, 0.13), (t, 0.13)]
    cornice = [(t, h - 0.2), (t + 0.02, h - 0.17), (t + 0.04, h - 0.1), (t + 0.07, h - 0.06), (t + 0.07, h), (t, h)]
    body = _cut(f, box_solid(f, 0.0, 0.0, 0.0, length, t, h), prism(f, groove, -0.1, h + 0.1))
    sweeps = [profile_x(f, skirting, 0.0, length), profile_x(f, cornice, 0.0, length)]
    _add(s, "IfcWall", "Wand", [body, *sweeps], keys=(WALL,), predefined_type="SOLIDWALL")
    return s


WINDOW = "fenster"


def windows(level: str) -> Scene:
    """hoch: sashes with glazing bars, shaped sills; mitte: plain sashes, box sill; tief: one pane in a prismatic lining."""
    s = Scene.new("Fenster")
    f = s.ifc_file
    length, t, h = 3.0, 0.3, 2.8
    x0, x1, z0, z1 = 0.9, 2.1, 0.9, 2.3
    _floor(s, -0.5, -0.8, length + 0.5, 1.2)
    wall = _cut(f, box_solid(f, 0.0, 0.0, 0.0, length, t, h), box_solid(f, x0, -0.1, z0, x1, t + 0.1, z1))
    _add(s, "IfcWall", "Aussenwand", [wall], predefined_type="SOLIDWALL")
    window: list[ifcopenshell.entity_instance] = []
    panes: list[ifcopenshell.entity_instance] = []
    if level == TIEF:
        lining = 0.04
        window.append(_ring(f, x0, z0, x1, z1, lining, 0.0, t))
        panes.append(box_solid(f, x0 + lining, 0.14, z0 + lining, x1 - lining, 0.16, z1 - lining))
    else:
        fy0, fy1, fw, sw = 0.1, 0.18, 0.06, 0.055
        xm = (x0 + x1) / 2
        window += [_ring(f, x0, z0, x1, z1, fw, fy0, fy1), box_solid(f, xm - 0.03, fy0, z0, xm + 0.03, fy1, z1)]
        for a, b in ((x0 + fw, xm - 0.03), (xm + 0.03, x1 - fw)):
            window.append(_ring(f, a, z0 + fw, b, z1 - fw, sw, fy0 + 0.02, fy1 + 0.02))
            ga, gb, gz0, gz1 = a + sw, b - sw, z0 + fw + sw, z1 - fw - sw
            panes.append(box_solid(f, ga, 0.145, gz0, gb, 0.155, gz1))
            if level == HOCH:
                bar, gm = 0.025, (ga + gb) / 2
                window.append(box_solid(f, gm - bar / 2, 0.13, gz0, gm + bar / 2, 0.17, gz1))
                for k in (1, 2):
                    z = gz0 + (gz1 - gz0) * k / 3
                    window.append(box_solid(f, ga, 0.13, z - bar / 2, gb, 0.17, z + bar / 2))
        if level == HOCH:
            sill = [(fy1, z0 - 0.01), (t + 0.04, z0 - 0.02), (t + 0.04, z0 - 0.04), (t + 0.065, z0 - 0.04), (t + 0.065, z0), (fy1, z0 + 0.03)]
            window += [profile_x(f, sill, x0 - 0.04, x1 + 0.04), box_solid(f, x0 - 0.05, -0.05, z0, x1 + 0.05, fy0, z0 + 0.025)]
        else:
            window.append(box_solid(f, x0 - 0.03, fy1, z0 - 0.04, x1 + 0.03, t + 0.05, z0 + 0.02))
    _add(s, "IfcWindow", "Fenster", window, keys=(WINDOW,), predefined_type="WINDOW")
    for i, pane in enumerate(panes):
        s.add("IfcPlate", f"Glas-{i + 1}", [pane], predefined_type="CURTAIN_PANEL")
    return s


DOOR = "tuer"


def doors(level: str) -> Scene:
    """hoch: lining, architraves, panelled leaf, handle, threshold; mitte: frame and flat leaf; tief: one block."""
    s = Scene.new("Tueren")
    f = s.ifc_file
    length, t, h = 3.5, 0.15, 2.8
    x0, x1, dh = 1.2, 2.2, 2.1
    _floor(s, -0.5, -0.8, length + 0.5, 1.4)
    _add(s, "IfcWall", "Innenwand", [_cut(f, box_solid(f, 0.0, 0.0, 0.0, length, t, h), box_solid(f, x0, -0.1, -0.1, x1, t + 0.1, dh))], predefined_type="PARTITIONING")
    if level == TIEF:
        door = [box_solid(f, x0, 0.0, 0.0, x1, t, dh)]
    elif level == MITTE:
        fw = 0.05
        door = [_frame(f, x0, x1, dh, fw, -0.01, t + 0.01), box_solid(f, x0 + fw, t - 0.05, 0.005, x1 - fw, t - 0.01, dh - fw)]
    else:
        fw, aw = 0.04, 0.07
        lx0, lx1, lz1, ly0, ly1, stile = x0 + fw, x1 - fw, dh - fw, t - 0.055, t - 0.01, 0.12
        fields = [box_solid(f, lx0 + stile, ly1 - 0.012, z_lo, lx1 - stile, ly1 + 0.1, z_hi) for z_lo, z_hi in ((0.18, 0.95), (1.12, lz1 - stile))]
        door = [
            _frame(f, x0, x1, dh, fw, 0.0, t),
            _frame(f, x0 - aw + fw, x1 + aw - fw, dh + aw - fw, aw, t, t + 0.015),
            _frame(f, x0 - aw + fw, x1 + aw - fw, dh + aw - fw, aw, -0.015, 0.0),
            _cut(f, box_solid(f, lx0, ly0, 0.015, lx1, ly1, lz1), *fields),
            box_solid(f, lx1 - 0.11, ly1, 0.97, lx1 - 0.05, ly1 + 0.012, 1.13),
            box_solid(f, lx1 - 0.09, ly1, 1.03, lx1 - 0.07, ly1 + 0.07, 1.05),
            box_solid(f, lx1 - 0.24, ly1 + 0.05, 1.03, lx1 - 0.07, ly1 + 0.07, 1.05),
            box_solid(f, x0, 0.0, 0.0, x1, t, 0.012),
        ]
    _add(s, "IfcDoor", "Tuer", door, keys=(DOOR,), predefined_type="DOOR")
    return s


FACADE = "fassade"
_BAYS = (0.0, 1.5, 3.0, 4.5, 6.0)
# Relative row heights within one storey (spandrel / glass / head), scaled per floor.
_ROW_RATIOS = (0.0, 0.9 / 3.4, 2.7 / 3.4, 1.0)
_DOOR_BAY = 2
_STOREY_H = 3.4
_FACADE_SEAM = 0.02  # hairline joint at the storey border


def _facade_rows(z0: float, z1: float) -> tuple[float, float, float, float]:
    h = z1 - z0
    r0, r1, r2, r3 = _ROW_RATIOS
    return (z0 + r0 * h, z0 + r1 * h, z0 + r2 * h, z0 + r3 * h)


def facade(level: str) -> Scene:
    """hoch: profiled mullions with cover caps; mitte/tief: opaque vs transparent fields only (no profiles).

    mitte: entrance as a separate white IfcDoor; tief: door bay as transparent field only.
    Context: Geschossdecke stops at the façade inner face. Both storeys show the same coloured
    façade detail, separated only by a thin joint at the storey border (no large gap / wall stub).
    """
    s = Scene.new("Fassade")
    f = s.ifc_file
    facade_inner = 0.02
    eg_bot, eg_top = 0.0, _STOREY_H
    og_bot = _STOREY_H + _FACADE_SEAM
    og_top = og_bot + _STOREY_H
    # Slab stops at the façade inner face; its edge reads as the thin storey joint.
    _floor(s, -0.4, -3.0, _BAYS[-1] + 0.4, facade_inner)
    _floor(s, -0.4, -3.0, _BAYS[-1] + 0.4, facade_inner, _STOREY_H + 0.25, name="Decke")

    wall: list[ifcopenshell.entity_instance] = []
    glass: list[ifcopenshell.entity_instance] = []
    door: list[ifcopenshell.entity_instance] = []

    def fields(z0: float, z1: float, *, with_door: bool) -> None:
        rows = _facade_rows(z0, z1)
        if level != HOCH:
            # Detailstufe 1 / Tief: continuous opaque vs transparent — no profiles, no bay grid.
            x0, x1 = _BAYS[0], _BAYS[-1]
            if with_door:
                xd0, xd1 = _BAYS[_DOOR_BAY], _BAYS[_DOOR_BAY + 1]
                wall.extend(
                    [
                        box_solid(f, x0, 0.04, rows[0], xd0, 0.12, rows[1]),
                        box_solid(f, xd1, 0.04, rows[0], x1, 0.12, rows[1]),
                        box_solid(f, x0, 0.04, rows[2], x1, 0.12, rows[3]),
                    ]
                )
                # Glass only beside the door bay (not in the opening).
                glass.extend(
                    [
                        box_solid(f, x0, 0.07, rows[1], xd0, 0.09, rows[2]),
                        box_solid(f, xd1, 0.07, rows[1], x1, 0.09, rows[2]),
                    ]
                )
                if level == MITTE:
                    # Separate white IfcDoor (not accented) — same idea as Wandsystem innen.
                    fw = 0.08
                    dh = rows[2]
                    door.extend(
                        [
                            _frame(f, xd0, xd1, dh, fw, 0.04, 0.12),
                            box_solid(f, xd0 + fw, 0.06, 0.005, xd1 - fw, 0.10, dh - fw),
                        ]
                    )
                else:
                    # Tief: door bay as transparent field only (no separate door element).
                    glass.append(box_solid(f, xd0, 0.07, rows[0], xd1, 0.09, rows[2]))
            else:
                wall.extend(
                    [
                        box_solid(f, x0, 0.04, rows[0], x1, 0.12, rows[1]),
                        box_solid(f, x0, 0.04, rows[2], x1, 0.12, rows[3]),
                    ]
                )
                glass.append(box_solid(f, x0, 0.07, rows[1], x1, 0.09, rows[2]))
            return

        m = 0.06
        cells: list[tuple[float, float, float, float, str]] = []
        for i in range(len(_BAYS) - 1):
            for j in range(len(rows) - 1):
                if with_door and i == _DOOR_BAY and j == 0:
                    cells.append((_BAYS[i], rows[0], _BAYS[i + 1], rows[2], "door"))
                elif not (with_door and i == _DOOR_BAY and j == 1):
                    cells.append((_BAYS[i], rows[j], _BAYS[i + 1], rows[j + 1], "glass" if j == 1 else "opaque"))
        for x in _BAYS:
            wall.append(box_solid(f, x - m / 2, 0.02, z0 - m / 2, x + m / 2, 0.14, z1 + m / 2))
            wall.append(box_solid(f, x - 0.025, 0.14, z0 - m / 2, x + 0.025, 0.18, z1 + m / 2))
        for i in range(len(_BAYS) - 1):
            for z in rows:
                if with_door and i == _DOOR_BAY and abs(z - rows[1]) < 1e-9:
                    continue
                xa, xb = _BAYS[i] + m / 2, _BAYS[i + 1] - m / 2
                wall.append(box_solid(f, xa, 0.02, z - m / 2, xb, 0.14, z + m / 2))
                wall.append(box_solid(f, xa, 0.14, z - 0.025, xb, 0.18, z + 0.025))
        for x0, z_lo, x1, z_hi, kind in cells:
            xa, za, xb, zb = x0 + m / 2, z_lo + m / 2, x1 - m / 2, z_hi - m / 2
            if kind == "opaque":
                wall.append(box_solid(f, xa, 0.06, za, xb, 0.1, zb))
            elif kind == "glass":
                glass.append(box_solid(f, xa, 0.075, za, xb, 0.085, zb))
            else:
                # Door only on the ground storey (z0 == 0).
                xm = (xa + xb) / 2
                door.extend(
                    [
                        _frame(f, xa, xb, zb, 0.08, 0.04, 0.12),
                        box_solid(f, xm - 0.03, 0.04, 0.0, xm + 0.03, 0.12, zb),
                    ]
                )
                glass.extend(
                    box_solid(f, a, 0.075, 0.08, b, 0.085, zb - 0.08)
                    for a, b in ((xa + 0.08, xm - 0.03), (xm + 0.03, xb - 0.08))
                )

    fields(eg_bot, eg_top, with_door=True)
    fields(og_bot, og_top, with_door=False)
    _add(s, "IfcCurtainWall", "Fassade", wall, keys=(FACADE,))
    if door:
        _add(s, "IfcDoor", "Eingang", door, predefined_type="DOOR")
    for i, pane in enumerate(glass):
        s.add("IfcPlate", f"Glas-{i + 1}", [pane], predefined_type="CURTAIN_PANEL")
    return s


WALL_SYSTEM = "wandsystem-innen"
# Interior partition: same overall envelope at every level; door bay on the right.
_WS_BAYS = (0.0, 1.2, 2.4, 3.3, 4.2)  # door bay = index 2 (2.4–3.3)
_WS_ROWS = (0.0, 2.1, 2.8)  # door head / ceiling
_WS_DOOR_BAY = 2
_WS_Y0, _WS_Y1 = 1.8, 1.9  # partition plane (thickness 0.1)


def wall_system_interior(level: str) -> Scene:
    """Interior curtain-wall partition in a room.

    mitte/tief: one wall of overall thickness + door (no profiles / divisions).
    hoch: posts, rails and individual plates + door. Same envelope and door bay.
    """
    s = Scene.new("Wandsystem innen")
    f = s.ifc_file
    room_w, room_d, h = _WS_BAYS[-1] + 0.3, 3.6, _WS_ROWS[-1]
    xd0, xd1 = _WS_BAYS[_WS_DOOR_BAY], _WS_BAYS[_WS_DOOR_BAY + 1]
    dh = _WS_ROWS[1]
    y0, y1 = _WS_Y0, _WS_Y1
    _floor(s, -0.2, -0.2, room_w, room_d)
    _back_walls(s, room_w, room_d, h)

    wall: list[ifcopenshell.entity_instance] = []
    door: list[ifcopenshell.entity_instance] = []
    plates: list[ifcopenshell.entity_instance] = []

    # Door leaf + frame (not accented) — same at every level.
    fw = 0.05
    door.extend(
        [
            _frame(f, xd0, xd1, dh, fw, y0 - 0.01, y1 + 0.01),
            box_solid(f, xd0 + fw, y0 + 0.02, 0.005, xd1 - fw, y1 - 0.02, dh - fw),
        ]
    )

    if level != HOCH:
        # Detailstufe 1: one continuous wall; door opening cut out.
        body = _cut(
            f,
            box_solid(f, _WS_BAYS[0], y0, 0.0, _WS_BAYS[-1], y1, h),
            box_solid(f, xd0, y0 - 0.05, -0.05, xd1, y1 + 0.05, dh),
        )
        wall.append(body)
    else:
        # Detailstufe 2: posts, rails, opaque / glass plates.
        m = 0.05
        for x in _WS_BAYS:
            wall.append(box_solid(f, x - m / 2, y0, -m / 2, x + m / 2, y1, h + m / 2))
        for i in range(len(_WS_BAYS) - 1):
            for z in _WS_ROWS:
                if i == _WS_DOOR_BAY and z < dh - 1e-9:
                    continue  # no rail through the door opening
                xa, xb = _WS_BAYS[i] + m / 2, _WS_BAYS[i + 1] - m / 2
                wall.append(box_solid(f, xa, y0, z - m / 2, xb, y1, z + m / 2))
        for i in range(len(_WS_BAYS) - 1):
            for j in range(len(_WS_ROWS) - 1):
                if i == _WS_DOOR_BAY and j == 0:
                    continue
                xa = _WS_BAYS[i] + m / 2
                xb = _WS_BAYS[i + 1] - m / 2
                za = _WS_ROWS[j] + m / 2
                zb = _WS_ROWS[j + 1] - m / 2
                if j == 0:
                    # Opaque lower panels belong to the curtain wall.
                    wall.append(box_solid(f, xa, y0 + 0.02, za, xb, y1 - 0.02, zb))
                else:
                    # Upper glass fields as plates.
                    ym = (y0 + y1) / 2
                    plates.append(box_solid(f, xa, ym - 0.005, za, xb, ym + 0.005, zb))

    _add(s, "IfcCurtainWall", "Wandsystem", wall, keys=(WALL_SYSTEM,))
    _add(s, "IfcDoor", "Tuer", door, predefined_type="DOOR")
    for i, pane in enumerate(plates):
        s.add("IfcPlate", f"Glas-{i + 1}", [pane], predefined_type="CURTAIN_PANEL")
    return s


ROOF = "dach"
_EAVE, _RIDGE, _YM, _DEPTH, _WIDTH = 2.6, 4.4, 2.5, 5.0, 6.0
_PITCH = (_RIDGE - _EAVE) / _YM


def _roof_z(y: float) -> float:
    return _RIDGE - _PITCH * abs(y - _YM)


def _gable(y_lo: float, y_hi: float, o0: float, o1: float) -> list[tuple[float, float]]:
    """Gable roof section (y, z) between vertical offsets ``o0`` and ``o1`` above the roof plane."""
    return [
        (y_lo, _roof_z(y_lo) + o0), (_YM, _RIDGE + o0), (y_hi, _roof_z(y_hi) + o0),
        (y_hi, _roof_z(y_hi) + o1), (_YM, _RIDGE + o1), (y_lo, _roof_z(y_lo) + o1),
    ]


def _slope_band(y0: float, y1: float, o0: float, o1: float) -> list[tuple[float, float]]:
    """Section (y, z) of a strip on the front slope between ``y0`` and ``y1``."""
    return [(y0, _roof_z(y0) + o0), (y1, _roof_z(y1) + o0), (y1, _roof_z(y1) + o1), (y0, _roof_z(y0) + o1)]


def roofs(level: str) -> Scene:
    """The front slope is cut away at the near gable to show the build-up.

    hoch: structural + insulation (two layers) stepped back at the cut, same rectangular rafters as mitte,
    eave and barge boards, ridge cap, roof window and detailed chimney; mitte: one layer on regular rafters,
    openings for roof window and chimney; tief: one solid layer only.
    """
    s = Scene.new("Dach")
    f = s.ifc_file
    w, d, t, ov = _WIDTH, _DEPTH, 0.25, 0.4
    _floor(s, -0.8, -0.8, w + 0.8, d + 0.8)
    _add(s, "IfcWall", "Aussenwaende", [_cut(f, box_solid(f, 0.0, 0.0, 0.0, w, d, _EAVE), box_solid(f, 0.25, 0.25, -0.1, w - 0.25, d - 0.25, _EAVE + 0.1))], predefined_type="SOLIDWALL")
    s.add("IfcWall", "Giebel", [profile_x(f, [(0.0, _EAVE), (d, _EAVE), (_YM, _RIDGE)], x, x + 0.25) for x in (0.0, w - 0.25)], predefined_type="SOLIDWALL")
    win = (1.95, 2.85, 3.3, 4.2)
    chimney = (1.2, 1.8, 3.0, 3.5)
    cut_x = 3.3

    def opening(x0: float) -> ifcopenshell.entity_instance:
        return box_solid(f, x0, _YM, 0.0, w + ov + 1.0, d + ov + 1.0, 10.0)

    holes = [box_solid(f, xa, ya, 0.0, xb, yb, 10.0) for xa, xb, ya, yb in (win, chimney)] if level != TIEF else []
    if level == HOCH:
        # Two layers: structural (lower) + insulation (upper, follows the roof slope).
        layers = [(0.0, 0.14, ov, cut_x), (0.14, t, ov + 0.05, cut_x - 0.25)]
    else:
        layers = [(0.0, t, ov, cut_x)]
    roof = [_cut(f, profile_x(f, _gable(-o, d + o, o0, o1), -o, w + o), *holes, opening(x0)) for o0, o1, o, x0 in layers]
    if level == HOCH:
        eave = d + ov
        cap_z = _RIDGE + t - _PITCH * 0.12
        roof += [
            _cut(f, box_solid(f, -ov, eave, _roof_z(eave) - 0.12, w + ov, eave + 0.03, _roof_z(eave) + 0.21), opening(cut_x - 0.25)),
            _cut(f, profile_x(f, _gable(-ov, d + ov, -0.12, 0.21), w + ov, w + ov + 0.03), opening(cut_x - 0.25)),
            _cut(f, profile_x(f, [(_YM - 0.12, cap_z), (_YM + 0.12, cap_z), (_YM, _RIDGE + t + 0.08)], -ov - 0.05, w + ov + 0.05), opening(cut_x - 0.25)),
        ]
    _add(s, "IfcRoof", "Dach", roof, keys=(ROOF,), predefined_type="GABLE_ROOF")
    if level != TIEF:
        xs = [0.5 + 0.6 * i for i in range(9)]
        # Rectangular rafters for mitte and hoch (no steel I-profiles; Tragwerk is Unter-/Überzüge).
        rafters = [_cut(f, profile_x(f, _gable(-ov + 0.02, d + ov - 0.02, -0.2, 0.0), x - 0.06, x + 0.06), *holes) for x in xs]
        _add(s, "IfcMember", "Sparren", rafters, keys=(ROOF,), predefined_type="RAFTER")
    if level == TIEF:
        return s
    xa, xb, ya, yb = win
    frame = [profile_x(f, _slope_band(ya, yb, 0.0, t + 0.06), xa, xb)]
    if level == HOCH:
        frame.append(profile_x(f, _slope_band(ya - 0.08, yb + 0.08, t - 0.02, t + 0.01), xa - 0.08, xb + 0.08))
    s.add("IfcWindow", "Dachfenster", frame, predefined_type="SKYLIGHT")
    s.add("IfcPlate", "Dachfenster-Glas", [profile_x(f, _slope_band(ya + 0.06, yb - 0.06, t + 0.06, t + 0.07), xa + 0.06, xb - 0.06)], predefined_type="CURTAIN_PANEL")
    ca, cb, cy0, cy1 = chimney
    stack = [box_solid(f, ca, cy0, _EAVE, cb, cy1, 5.0)]
    if level == HOCH:
        stack += [box_solid(f, ca - 0.08, cy0 - 0.08, 5.0, cb + 0.08, cy1 + 0.08, 5.07)]
        stack += [vertical_cylinder_solid(f, x, (cy0 + cy1) / 2, 5.07, 0.07, 0.25) for x in (ca + 0.15, cb - 0.15)]
    s.add("IfcChimney", "Kamin", stack)
    return s


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------

SLAB = "decken-flachdacher"
BASE_SLAB = "bodenplatte"
FLOOR_SLAB = "decke"
FLAT_ROOF = "flachdach"
BALCONY = "balkone"
_SLAB_KEYS = (BASE_SLAB, FLOOR_SLAB, FLAT_ROOF, BALCONY)


def slabs(level: str) -> Scene:
    """Separate IfcSlab kinds in one vignette: Bodenplatte, Geschossdecke, Balkon, Flachdach.

    Each kind has its own accent key so Detailstufe-1 cards can highlight one element.
    mitte/tief: one layer each; hoch: structural slab + covering/Aufbau as context (not accented),
    roof covering tapered for drainage. Near corner is cut open so the layer edges read in isometric.
    """
    s = Scene.new("Decken")
    f = s.ifc_file
    w, d = 5.0, 4.0
    z_base, z_floor, z_roof = 0.0, 2.9, 5.8
    t_one = 0.32
    t_struct, t_cover = 0.30, 0.18
    # Back and far-side walls only — near corner stays open for the cutaway.
    s.add("IfcWall", "Wand-Rueck", [box_solid(f, 0.0, d - 0.25, z_base, w, d, z_roof + 0.55)], predefined_type="SOLIDWALL")
    s.add("IfcWall", "Wand-Seite", [box_solid(f, w - 0.25, 0.0, z_base, w, d - 0.25, z_roof + 0.55)], predefined_type="SOLIDWALL")
    # Rectangular bite from the near corner so layer edges are visible in isometric.
    cut = 1.6
    bite = box_solid(f, -0.5, -0.5, z_base - 1.0, cut, cut, z_roof + 1.0)
    shaft = box_solid(f, 3.0, 0.7, z_floor - 0.5, 3.8, 1.5, z_floor + 1.0)
    # Balcony cantilever on the open near edge (external floor slab), clear of the cutaway.
    bx0, bx1, by0, by1 = 1.8, 3.6, -1.4, 0.05

    if level == HOCH:
        gap = 0.06  # air gap so structural slab and covering read as two bodies

        def add_pair(
            name: str,
            predefined: str,
            key: str,
            z0: float,
            *,
            hole: ifcopenshell.entity_instance | None = None,
            tapered: bool = False,
            solid=None,
            covering_type: str = "FLOORING",
        ):
            z1 = z0 + t_struct
            z_cover0 = z1 + gap
            body = solid if solid is not None else box_solid(f, 0.0, 0.0, z0, w, d, z1)
            struct = _cut(f, body, bite, *([hole] if hole else []))
            if tapered:
                # Drainage slope: thick at near edge, thin at far edge.
                cover = _cut(
                    f,
                    profile_x(
                        f,
                        [(0.0, z_cover0), (d, z_cover0), (d, z_cover0 + 0.05), (0.0, z_cover0 + 0.35)],
                        0.0,
                        w,
                    ),
                    bite,
                )
            else:
                if solid is not None:
                    cover = box_solid(f, bx0, by0, z_cover0, bx1, by1, z_cover0 + t_cover)
                else:
                    cover = _cut(f, box_solid(f, 0.0, 0.0, z_cover0, w, d, z_cover0 + t_cover), bite, *([hole] if hole else []))
            # Only the Rohplatte/Rohdecke is the slab element; Aufbau is Bodenaufbauten / Dachaufbau.
            _add(s, "IfcSlab", f"{name}-Tragwerk", [struct], keys=(key,), predefined_type=predefined)
            _add(s, "IfcCovering", f"{name}-Aufbau", [cover], predefined_type=covering_type)

        add_pair("Bodenplatte", "BASESLAB", BASE_SLAB, z_base - t_struct)
        add_pair("Decke", "FLOOR", FLOOR_SLAB, z_floor - t_struct, hole=shaft)
        add_pair(
            "Balkon",
            "FLOOR",
            BALCONY,
            z_floor - t_struct,
            solid=box_solid(f, bx0, by0, z_floor - t_struct, bx1, by1, z_floor),
        )
        add_pair("Flachdach", "ROOF", FLAT_ROOF, z_roof, tapered=True, covering_type="ROOFING")
        return s

    # One layer per slab kind.
    t = t_one

    def one(z0: float, z1: float, *, hole: ifcopenshell.entity_instance | None = None, x0=0.0, y0=0.0, x1=None, y1=None):
        x1 = w if x1 is None else x1
        y1 = d if y1 is None else y1
        solid = box_solid(f, x0, y0, z0, x1, y1, z1)
        cutters = []
        # Only the main building footprint gets the corner bite.
        if level == MITTE and x0 == 0.0 and y0 == 0.0 and x1 == w and y1 == d:
            cutters.append(bite)
        if hole is not None:
            cutters.append(hole)
        return [_cut(f, solid, *cutters)] if cutters else [solid]

    _add(s, "IfcSlab", "Bodenplatte", one(z_base - t, z_base), keys=(BASE_SLAB,), predefined_type="BASESLAB")
    _add(
        s,
        "IfcSlab",
        "Decke",
        one(z_floor - t, z_floor, hole=shaft if level == MITTE else None),
        keys=(FLOOR_SLAB,),
        predefined_type="FLOOR",
    )
    _add(
        s,
        "IfcSlab",
        "Balkon",
        one(z_floor - t, z_floor, x0=bx0, y0=by0, x1=bx1, y1=by1),
        keys=(BALCONY,),
        predefined_type="FLOOR",
    )
    _add(s, "IfcSlab", "Flachdach", one(z_roof, z_roof + t), keys=(FLAT_ROOF,), predefined_type="ROOF")
    return s


def slab_catalog(level: str) -> Scene:
    """Exploded stack for single-kind Detailstufe cards (Bodenplatte / Decke / Balkon / Flachdach).

    Inspired by pragmaticBIM ARC-SLAB-* vignettes: separated plates, no enclosing walls.
    mitte/tief: one layer; hoch: structural slab accented, covering/Aufbau as unaccented context
    (roof covering tapered for drainage).
    """
    s = Scene.new("Platten")
    f = s.ifc_file
    t = 0.32
    t_struct, t_cover, gap = 0.28, 0.16, 0.05
    # Footprints: Bodenplatte and Flachdach match the floor slab; balcony cantilevers from the floor.
    floor = (0.6, 0.6, 5.4, 4.4)
    base = floor
    roof = floor
    balcony = (5.4, 1.4, 6.8, 3.6)
    z_base, z_floor, z_roof = 0.0, 2.2, 4.4

    def plate(
        name: str,
        key: str,
        predefined: str,
        bb: tuple[float, float, float, float],
        z0: float,
        *,
        tapered: bool = False,
        covering_type: str = "FLOORING",
    ):
        x0, y0, x1, y1 = bb
        if level == HOCH:
            z1 = z0 + t_struct
            z_cover0 = z1 + gap
            _add(s, "IfcSlab", f"{name}-Tragwerk", [box_solid(f, x0, y0, z0, x1, y1, z1)], keys=(key,), predefined_type=predefined)
            if tapered:
                cover = profile_x(f, [(y0, z_cover0), (y1, z_cover0), (y1, z_cover0 + 0.04), (y0, z_cover0 + 0.28)], x0, x1)
            else:
                cover = box_solid(f, x0, y0, z_cover0, x1, y1, z_cover0 + t_cover)
            # Aufbau belongs to Bodenaufbauten / Dachaufbau — show as context, do not accent.
            _add(s, "IfcCovering", f"{name}-Aufbau", [cover], predefined_type=covering_type)
        else:
            _add(s, "IfcSlab", name, [box_solid(f, x0, y0, z0, x1, y1, z0 + t)], keys=(key,), predefined_type=predefined)

    plate("Bodenplatte", BASE_SLAB, "BASESLAB", base, z_base)
    plate("Decke", FLOOR_SLAB, "FLOOR", floor, z_floor)
    plate("Balkon", BALCONY, "FLOOR", balcony, z_floor)
    plate("Flachdach", FLAT_ROOF, "ROOF", roof, z_roof, tapered=True, covering_type="ROOFING")
    return s


COLUMN = "stuetze"


def columns(level: str) -> Scene:
    """Steel and concrete column. hoch: HEB with plates, chamfered concrete with plinth and capital;
    mitte: plain I-profile and square column with box capital; tief: rectangular boxes."""
    s = Scene.new("Stuetzen")
    f = s.ifc_file
    h = 3.0
    _floor(s, -0.6, -0.6, 3.4, 1.6)
    _floor(s, -0.6, -0.6, 3.4, 1.6, h + 0.25, dotted=True, name="Decke")
    sx, sy, cx, cy = 0.7, 0.5, 2.2, 0.5
    b, c = 0.24, 0.35
    i_plan = _i_section(sx, sy - b / 2, b, b, 0.012, 0.02)
    if level == TIEF:
        steel = [box_solid(f, sx - b / 2, sy - b / 2, 0.0, sx + b / 2, sy + b / 2, h)]
        concrete = [box_solid(f, cx - c / 2, cy - c / 2, 0.0, cx + c / 2, cy + c / 2, h)]
    elif level == MITTE:
        # Square shaft with Stützenkopf abstracted as a wider box on top.
        kh, kw = 0.22, 0.28
        steel = [prism(f, i_plan, 0.0, h)]
        concrete = [
            box_solid(f, cx - c / 2, cy - c / 2, 0.0, cx + c / 2, cy + c / 2, h - kh),
            box_solid(f, cx - kw, cy - kw, h - kh, cx + kw, cy + kw, h),
        ]
    else:
        steel = [
            box_solid(f, sx - 0.2, sy - 0.2, 0.0, sx + 0.2, sy + 0.2, 0.03),
            prism(f, i_plan, 0.03, h - 0.02),
            box_solid(f, sx - 0.15, sy - 0.15, h - 0.02, sx + 0.15, sy + 0.15, h),
            *(vertical_cylinder_solid(f, sx + dx, sy + dy, 0.03, 0.015, 0.04, segments=8) for dx in (-0.16, 0.16) for dy in (-0.16, 0.16)),
        ]
        e, k = c / 2, 0.03
        octagon = [(cx - e + k, cy - e), (cx + e - k, cy - e), (cx + e, cy - e + k), (cx + e, cy + e - k), (cx + e - k, cy + e), (cx - e + k, cy + e), (cx - e, cy + e - k), (cx - e, cy - e + k)]
        concrete = [
            box_solid(f, cx - 0.23, cy - 0.23, 0.0, cx + 0.23, cy + 0.23, 0.15),
            prism(f, octagon, 0.15, h - 0.25),
            frustum(f, cx, cy, h, h - 0.25, (0.26, 0.26), (e, e)),
        ]
    s.add("IfcColumn", "Stahlstuetze", steel, keys=(COLUMN,), predefined_type="COLUMN")
    s.add("IfcColumn", "Betonstuetze", concrete, keys=(COLUMN,), predefined_type="COLUMN")
    return s


BEAM = "traeger"


def beams(level: str) -> Scene:
    """hoch: I-beams with round pipe openings in the web; mitte: plain I-beams; tief: rectangles. Slab dotted."""
    s = Scene.new("Unterzuege")
    f = s.ifc_file
    w, d, h, bh = 6.0, 4.0, 3.3, 0.3
    _floor(s, -0.6, -0.6, w + 0.6, d + 0.6)
    _floor(s, -0.3, -0.3, w + 0.3, d + 0.3, h + 0.25, dotted=True, name="Decke")
    for x in (0.0, w):
        for y in (0.0, d):
            s.add("IfcColumn", f"Stuetze-{x}-{y}", [box_solid(f, x - 0.15, y - 0.15, 0.0, x + 0.15, y + 0.15, h - bh)], predefined_type="COLUMN")
    beam = []
    for y in (0.0, d):
        if level == TIEF:
            beam.append(box_solid(f, -0.15, y - 0.09, h - bh, w + 0.15, y + 0.09, h))
            continue
        profile = profile_x(f, _i_section(y, h - bh, 0.18, bh, 0.012, 0.02), -0.15, w + 0.15)
        if level == HOCH:
            # 32 facets stay below the 15° crease angle, so the openings read round.
            holes = [pipe_solid(f, (x, y - 0.05, h - bh / 2), (x, y + 0.05, h - bh / 2), 0.09, segments=32) for x in (1.2, 2.4, 3.6, 4.8)]
            profile = _cut(f, profile, *holes)
        beam.append(profile)
    _add(s, "IfcBeam", "Unterzuege", beam, keys=(BEAM,), predefined_type="BEAM")
    return s


STAIR = "treppe"


def stairs(level: str) -> Scene:
    """Concrete flight with a sloped soffit on every level.

    tief: flight only, standing on the floor; mitte: flight spanning floor to landing without
    bearings; hoch: flight on elastomer bearings set into pockets of the floor and the landing,
    the top step extended into the landing, plus tread and riser covering with nosing and a joint
    to the stairwell wall.
    """
    s = Scene.new("Treppe")
    f = s.ifc_file
    n, rise, go, width, landing_t = 12, 0.175, 0.28, 1.2, 0.3
    run, top = (n - 1) * go, n * rise
    waist = landing_t * go / (go**2 + rise**2) ** 0.5  # soffit meets the landing underside flush
    pad = 0.03
    gap = 0.02 if level == HOCH else 0.0
    tongue, tongue_t, foot_len, joint = 0.25, 0.2, 0.3, 0.02  # tongue_t > rise, or the tongue detaches from the flight
    if level == TIEF:
        _floor(s, -1.4, -0.6, run + 1.0, width + 0.8)
    elif level == MITTE:
        # Continuous slab; wall sits on top. No bearing pockets.
        s.add(
            "IfcSlab",
            "Boden",
            [box_solid(f, -1.4, -0.6, -0.25, run + 1.0, width + 0.8, 0.0)],
            predefined_type="FLOOR",
        )
    else:
        floor = box_solid(f, -1.4, -0.6, -0.25, run + 1.0, width + 0.8, 0.0)
        pocket = box_solid(f, run - foot_len - joint, gap - joint, -pad, run + joint, width + joint, 0.01)
        _add(s, "IfcSlab", "Boden", [_cut(f, floor, pocket)], predefined_type="FLOOR")
    s.add("IfcWall", "Treppenhauswand", [box_solid(f, -1.4, -0.2, 0.0, run + 1.0, 0.0, top + 0.9)], predefined_type="SOLIDWALL")
    treads = [(run - (i + 1) * go, run - i * go, (i + 1) * rise) for i in range(n - 1)]
    drop = waist * (go**2 + rise**2) ** 0.5 / go

    def soffit(x: float) -> float:
        """Underside parallel to the nosing line ``z = (run - x) * rise / go + rise``, one waist lower."""
        return (run - x) * rise / go + rise - drop

    steps = [(run, 0.0)]
    for xa, xb, z in treads:
        steps += [(xb, z), (xa, z)]
    landing = box_solid(f, -1.4, -0.2, top - landing_t, 0.0, width, top)
    if level in (TIEF, MITTE):
        s.add("IfcSlab", "Podest", [landing], predefined_type="LANDING")
        flight = [*steps, (0.0, soffit(0.0)), (run - (drop - rise) * go / rise, 0.0)]
    else:
        # The top step runs on into a landing pocket; both bearings lie flush inside the slabs.
        landing = box_solid(f, -1.4, -0.2, top - landing_t, 0.0, width, top)
        seat = top - tongue_t
        pocket = box_solid(f, -tongue - joint, gap - joint, seat - pad, 0.01, width + joint, top + 0.01)
        _add(s, "IfcSlab", "Podest", [_cut(f, landing, pocket)], predefined_type="LANDING")
        flight = [
            *steps,
            (0.0, top),
            (-tongue, top),
            (-tongue, seat),
            (joint, seat),
            (joint, soffit(joint)),
            (run - foot_len, soffit(run - foot_len)),
            (run - foot_len, 0.0),
        ]
        s.add(
            "IfcDiscreteAccessory",
            "Auflager",
            [box_solid(f, run - foot_len, gap, -pad, run, width, 0.0), box_solid(f, -tongue, gap, seat - pad, 0.0, width, seat)],
            object_type="Elastomerlager",
        )
    parts = [profile_y(f, flight, gap, width)]
    if level == HOCH:
        cover = 0.03
        for i, (xa, xb, z) in enumerate(treads):
            nosing = [(xa, z), (xb + 0.02, z), (xb + 0.03, z + 0.01), (xb + 0.03, z + 0.02), (xb + 0.02, z + cover), (xa, z + cover)]
            below = z - rise + (cover if i else 0.0)
            parts += [profile_y(f, nosing, gap, width), box_solid(f, xb, gap, below, xb + 0.01, width, z)]
    s.add("IfcStair", "Treppe", parts, keys=(STAIR,), predefined_type="STRAIGHT_RUN_STAIR")
    return s


RAILING = "gelaender"


def railings(level: str) -> Scene:
    """hoch: posts with base plates (no screws), short leg plate fill, long leg balusters;
    mitte: corner posts only, short leg plate fill, long leg balusters;
    tief: one closed body from the slab to the handrail."""
    s = Scene.new("Gelaender")
    f = s.ifc_file
    w, d, h = 5.0, 3.0, 1.0
    _floor(s, 0.0, 0.0, w, d, name="Galerie")
    # Long run along the back edge; short run along the right edge.
    long_run = ((0.0, d - 0.1), (w - 0.1, d - 0.1))
    short_run = ((w - 0.1, d - 0.1), (w - 0.1, 0.0))
    runs = (long_run, short_run)
    if level == TIEF:
        a, b = d - 0.1, w - 0.1
        t = 0.025
        plan = [(0.0, a - t), (b - t, a - t), (b - t, 0.0), (b + t, 0.0), (b + t, a + t), (0.0, a + t)]
        s.add("IfcRailing", "Gelaender", [prism(f, plan, 0.0, h)], keys=(RAILING,), predefined_type="GUARDRAIL")
        return s

    def rail(z: float, size: float) -> list[ifcopenshell.entity_instance]:
        (a, corner), (_, b) = runs
        return [
            duct_solid(f, (a[0], a[1], z), (corner[0] + size / 2, corner[1], z), size, size),
            duct_solid(f, (corner[0], corner[1], z), (b[0], b[1], z), size, size),
        ]

    parts = rail(h - 0.025, 0.05) + rail(0.12, 0.03)
    spacing, size = 0.12, 0.018
    # Short side = plate fill; long side = balusters (both Detailstufe 1 and 2).
    balusters = set()
    for (ax, ay), (bx, by) in (long_run,):
        length = abs(bx - ax) + abs(by - ay)
        for k in range(int(length / spacing) + 1):
            u = min(k * spacing, length) / length
            balusters.add((round(ax + (bx - ax) * u, 3), round(ay + (by - ay) * u, 3)))
    for x, y in sorted(balusters):
        parts.append(box_solid(f, x - size / 2, y - size / 2, 0.135, x + size / 2, y + size / 2, h - 0.05))
    # Solid plate fill on the short corner leg (between bottom rail and handrail).
    pt = 0.012
    parts.append(box_solid(f, w - 0.1 - pt / 2, 0.08, 0.15, w - 0.1 + pt / 2, d - 0.18, h - 0.05))
    plate, half = 0.015, 0.075
    base = plate if level == HOCH else 0.0
    # Detailstufe 1: corner posts only. Detailstufe 2: posts at real spacing.
    corner_posts = ((half, d - 0.1), (w - 0.1, d - 0.1), (w - 0.1, half))
    all_posts = ((half, d - 0.1), (1.6, d - 0.1), (3.3, d - 0.1), (w - 0.1, d - 0.1), (w - 0.1, 1.5), (w - 0.1, half))
    # End posts sit inside the slab edge so the base plates do not overhang.
    for x, y in (all_posts if level == HOCH else corner_posts):
        parts.append(box_solid(f, x - 0.025, y - 0.025, base, x + 0.025, y + 0.025, h - 0.05))
        if level == HOCH:
            parts.append(box_solid(f, x - half, y - half, 0.0, x + half, y + half, plate))
    s.add("IfcRailing", "Gelaender", parts, keys=(RAILING,), predefined_type="GUARDRAIL")
    return s


RAMP = "rampe"


def ramps(level: str) -> Scene:
    """mitte/hoch: vertical heel on its own footing behind a rinne, Bodenplatte at the low end,
    Auflagerwand and a horizontal Fahrbahn slab continuing the road at the top; tief: wedge.
    All detailed parts share one Y range so the side view reads as a single section."""
    s = Scene.new("Rampe")
    f = s.ifc_file
    length, width, rise = 6.0, 1.5, 1.2
    t = 0.2
    y0, y1 = 0.0, width
    s.add("IfcWall", "Wand", [box_solid(f, -1.2, y0 - 0.25, 0.0, length + 1.4, y0 - 0.05, rise + 1.0)], predefined_type="SOLIDWALL")
    top = [(length, 0.0), (4.0, 0.45), (2.8, 0.45), (0.0, rise)]
    if level != TIEF:
        slab_t, heel_w, wall_t = 0.25, 0.2, 0.25
        rinne_w, rinne_d = 0.16, 0.12
        fund_over, fund_t = 0.17, 0.25
        road_len = 1.4
        x_heel = length - heel_w
        soffit = [(x, z - t) for x, z in top]
        z_heel = soffit[0][1] + (soffit[1][1] - soffit[0][1]) * heel_w / (length - soffit[1][0])
        section = [
            (length, -slab_t),
            *top,
            (-wall_t, rise),
            (-wall_t, rise - t),
            *reversed(soffit[1:]),
            (x_heel, z_heel),
            (x_heel, -slab_t),
        ]
        body = profile_y(f, section, y0, y1)
        x_rinne = length + rinne_w
        s.add("IfcSlab", "Bodenplatte", [box_solid(f, x_rinne, y0, -slab_t, length + 1.6, y1, 0.0)], predefined_type="BASESLAB")
        s.add("IfcDistributionChamberElement", "Rinne", [box_solid(f, length, y0, -slab_t, x_rinne, y1, -rinne_d)], predefined_type="TRENCH")
        s.add(
            "IfcFooting",
            "Rampenfundament",
            [box_solid(f, x_heel - fund_over, y0, -slab_t - fund_t, x_rinne, y1, -slab_t)],
            predefined_type="STRIP_FOOTING",
        )
        s.add("IfcWall", "Auflagerwand", [box_solid(f, -wall_t, y0, -slab_t, 0.0, y1, rise - t)], predefined_type="SOLIDWALL")
        # White horizontal slab continuing the upper road beyond the ramp head.
        s.add(
            "IfcSlab",
            "Fahrbahn",
            [box_solid(f, -wall_t - road_len, y0, rise - slab_t, -wall_t, y1, rise)],
            predefined_type="FLOOR",
        )
    else:
        start = length - 0.25 * length / rise
        section = [(length, 0.0), (start, 0.0), (0.0, rise - 0.25), (0.0, rise)]
        body = profile_y(f, section, y0, y1)
        s.add("IfcSlab", "Podest", [box_solid(f, -1.2, y0, 0.0, 0.0, y1, rise)], predefined_type="LANDING")
        _floor(s, -1.2, y0 - 0.2, length + 0.6, y1 + 0.2)
    s.add("IfcRamp", "Rampe", [body], keys=(RAMP,), predefined_type="STRAIGHT_RUN_RAMP")
    return s


FOOTING = "fundament"


def footings(level: str) -> Scene:
    """mitte/hoch: stepped strip and pad footings; tief: not modelled (ghost). Base slab dotted."""
    s = Scene.new("Fundamente")
    f = s.ifc_file
    w, d = 6.0, 4.0
    s.add("IfcSlab", "Bodenplatte", [box_solid(f, 0.0, 0.0, -0.3, w, d, 0.0)], predefined_type="BASESLAB", dotted=True)
    s.add("IfcWall", "Wand-Rueck", [box_solid(f, 0.0, 0.0, 0.0, w, 0.25, 1.0)], predefined_type="SOLIDWALL")
    s.add("IfcWall", "Wand-Seite", [box_solid(f, 0.0, 0.25, 0.0, 0.25, d, 1.0)], predefined_type="SOLIDWALL")
    s.add("IfcColumn", "Stuetze", [box_solid(f, 2.85, 1.85, 0.0, 3.15, 2.15, 1.0)], predefined_type="COLUMN")

    def strip(width: float, z0: float, z1: float) -> ifcopenshell.entity_instance:
        o = (width - 0.25) / 2
        return _cut(f, box_solid(f, -o, -o, z0, w + o, d + o, z1), box_solid(f, 0.25 + o, 0.25 + o, z0 - 0.1, w - 0.25 - o, d - 0.25 - o, z1 + 0.1))

    def pad(half: float, z0: float, z1: float) -> ifcopenshell.entity_instance:
        return box_solid(f, 3.0 - half, 2.0 - half, z0, 3.0 + half, 2.0 + half, z1)

    parts = [strip(0.9, -0.9, -0.6), strip(0.55, -0.6, -0.3), pad(0.7, -0.9, -0.6), pad(0.45, -0.6, -0.3)]
    s.add("IfcFooting", "Fundamente", parts, keys=(FOOTING,), predefined_type="STRIP_FOOTING")
    if level == TIEF:
        s.volume(FOOTING)
    return s


# ---------------------------------------------------------------------------
# Interior
# ---------------------------------------------------------------------------

CEILING = "abgehaengte-decke"


def ceilings(level: str) -> Scene:
    """hoch: grid tiles with luminaires; mitte: one plate; tief: not modelled (ghost). Raw slab dotted."""
    s = Scene.new("Abgehaengte Decke")
    f = s.ifc_file
    w, d, zc = 5.0, 4.0, 2.6
    _floor(s, -0.2, -0.2, w, d)
    _back_walls(s, w, d, 3.0)
    _floor(s, -0.2, -0.2, w, d, 3.25, dotted=True, name="Rohdecke")
    if level == HOCH:
        nx, ny, gap = 8, 6, 0.012
        tx, ty = w / nx, d / ny
        lights = {(2, 2), (5, 3)}
        parts = [
            box_solid(f, i * tx + gap / 2, j * ty + gap / 2, zc, (i + 1) * tx - gap / 2, (j + 1) * ty - gap / 2, zc + 0.03)
            for i in range(nx)
            for j in range(ny)
            if (i, j) not in lights
        ]
        for i, j in lights:
            s.add("IfcLightFixture", f"Leuchte-{i}-{j}", [box_solid(f, i * tx + gap, j * ty + gap, zc - 0.02, (i + 1) * tx - gap, (j + 1) * ty - gap, zc + 0.08)], predefined_type="DIRECTIONSOURCE")
    else:
        parts = [box_solid(f, 0.0, 0.0, zc, w, d, zc + 0.04)]
    s.add("IfcCovering", "Abgehaengte Decke", parts, keys=(CEILING,), predefined_type="CEILING")
    if level == TIEF:
        s.volume(CEILING)
    return s


FURNITURE = "moebel"


def furniture(level: str) -> Scene:
    """Built-in wardrobe as 120 cm + 60 cm + 60 cm Hüllkörper modules; tief: ghost."""
    s = Scene.new("Moebel")
    f = s.ifc_file
    w, d = 5.0, 4.0
    _floor(s, -0.2, -0.2, w, d)
    _back_walls(s, w, d, 2.6)
    # Module widths 1.20 / 0.60 / 0.60 m — plain boxes, no fronts or shelves.
    depth, height, gap = 0.6, 2.4, 0.02
    modules = []
    x = 0.0
    for width in (1.2, 0.6, 0.6):
        modules.append(box_solid(f, x, 0.0, 0.0, x + width, depth, height))
        x += width + gap
    s.add(
        "IfcFurniture",
        "Einbauschrank",
        modules,
        keys=(FURNITURE,),
        predefined_type="USERDEFINED",
        object_type="Einbaumoebel",
    )
    if level == TIEF:
        s.volume(FURNITURE)
    return s


SANITARY = "sanitareinrichtung"


def sanitary_fixtures(level: str) -> Scene:
    """Bathroom corner: WC (cistern + oval bowl), washbasin with tap, shower tray and head.

    Soft library shapes with rounded corners — no seat, no flush plate. ``level`` unused (one modelling level).
    """
    s = Scene.new("Sanitaer")
    f = s.ifc_file
    w, d = 3.6, 2.4
    # Continuous slab extending past the walls so the walls clearly sit on top of it.
    _floor(s, -0.45, -0.45, w + 0.2, d + 0.2)
    _back_walls(s, w, d, 2.4)
    key = (SANITARY,)

    # Wall-hung WC: rounded cistern, oval bowl clear of the floor — no seat, no Betätigungsplatte.
    cx, cistern_w, cistern_d = 0.55, 0.50, 0.14
    bowl_w, bowl_d, bowl_h = 0.36, 0.50, 0.38
    z_bowl = 0.40
    cistern_z0, cistern_z1 = z_bowl - 0.02, z_bowl + 0.55
    cx0, cx1 = cx - cistern_w / 2, cx + cistern_w / 2
    bowl_cy = cistern_d + bowl_d * 0.52
    s.add(
        "IfcSanitaryTerminal",
        "WC",
        [
            _rounded_box(f, cx0, 0.0, cistern_z0, cx1, cistern_d, cistern_z1, 0.04),
            prism(f, _ellipse(cx, bowl_cy, bowl_w / 2, bowl_d * 0.48, segments=24), z_bowl, z_bowl + bowl_h),
        ],
        keys=key,
        predefined_type="TOILETPAN",
    )

    # Washbasin on the back wall with a simplified L-tap (rounded basin, cylindrical spout).
    bx, by, bz = 1.35, 0.0, 0.82
    bw, bd, bh = 0.55, 0.42, 0.12
    tap_x = bx + bw * 0.5
    s.add(
        "IfcSanitaryTerminal",
        "Lavabo",
        [
            _rounded_box(f, bx, by, bz, bx + bw, by + bd, bz + bh, 0.06),
            vertical_cylinder_solid(f, tap_x, by + 0.03, bz + bh, 0.018, 0.14, segments=16),
            pipe_solid(f, (tap_x, by + 0.03, bz + bh + 0.12), (tap_x, by + 0.16, bz + bh + 0.12), 0.014, segments=16),
        ],
        keys=key,
        predefined_type="WASHHANDBASIN",
    )

    # Shower on the right: rounded tray, wall arm + round head (no screen).
    sx0, sy0, tray = 2.35, 0.0, 0.05
    sx1, sy1 = 3.4, 1.05
    arm_x, arm_z = sx0 + 0.12, 1.90
    s.add(
        "IfcSanitaryTerminal",
        "Dusche",
        [
            _rounded_box(f, sx0, sy0, 0.0, sx1, sy1, tray, 0.08),
            pipe_solid(f, (arm_x, 0.0, arm_z), (arm_x, 0.38, arm_z), 0.016, segments=16),
            vertical_cylinder_solid(f, arm_x, 0.38, arm_z - 0.02, 0.055, 0.04, segments=20),
        ],
        keys=key,
        predefined_type="SHOWER",
    )
    return s


FLOOR_BUILDUP = "bodenaufbau"


def floor_buildups(level: str) -> Scene:
    """hoch: two floor finishes in one room, separated by an open joint; mitte: one covering over the whole room;
    tief: no covering, the information sits on the room."""
    s = Scene.new("Bodenaufbauten")
    f = s.ifc_file
    w, d, xs, joint = 6.0, 4.0, 3.6, 0.08
    s.add("IfcSlab", "Rohdecke", [box_solid(f, -0.2, -0.2, -0.25, w, d, 0.0)], predefined_type="FLOOR")
    _back_walls(s, w, d, 2.6)
    if level == TIEF:
        s.add("IfcSpace", "Raum", [box_solid(f, 0.0, 0.0, 0.0, w, d, 2.6)], keys=(FLOOR_BUILDUP,), predefined_type="SPACE")
        s.volume(FLOOR_BUILDUP)
        return s
    if level == MITTE:
        s.add("IfcCovering", "Bodenbelag", [box_solid(f, 0.0, 0.0, 0.0, w, d, 0.15)], keys=(FLOOR_BUILDUP,), predefined_type="FLOORING")
        return s
    s.add("IfcCovering", "Parkett", [box_solid(f, 0.0, 0.0, 0.0, xs - joint / 2, d, 0.15)], keys=(FLOOR_BUILDUP,), predefined_type="FLOORING")
    s.add("IfcCovering", "Platten", [box_solid(f, xs + joint / 2, 0.0, 0.0, w, d, 0.15)], keys=(FLOOR_BUILDUP,), predefined_type="FLOORING")
    return s


ROOM = "raum"


def _room_volume(level: str, x0: float, x1: float, d: float, z0: float, z1: float, beam: tuple[float, float, float]) -> list[tuple[float, float]] | None:
    """Section (x, z) of a space: hoch follows the slab soffit and the beam recess, mitte a plain box
    up to the beam underside, tief a flat footprint."""
    b0, b1, bz = beam
    if level == HOCH:
        return [(x0, z0), (x1, z0), (x1, z1), (b1, z1), (b1, bz), (b0, bz), (b0, z1), (x0, z1)]
    if level == MITTE:
        return [(x0, z0), (x1, z0), (x1, bz), (x0, bz)]
    return [(x0, z0), (x1, z0), (x1, z0 + 0.3), (x0, z0 + 0.3)]


def rooms(level: str) -> Scene:
    """hoch: space up to the slab soffit with beam recess; mitte: plain box up to the beam; tief: flat footprint."""
    s = Scene.new("Innenraum")
    f = s.ifc_file
    w, d, h = 5.0, 4.0, 3.0
    _floor(s, -0.2, -0.2, w, d)
    _back_walls(s, w, d, h)
    _floor(s, -0.2, -0.2, w, d, h + 0.25, dotted=True, name="Rohdecke")
    beam = (2.3, 2.7, 2.6)
    s.add("IfcBeam", "Unterzug", [box_solid(f, beam[0], 0.0, beam[2], beam[1], d, h)], predefined_type="BEAM")
    s.add("IfcSpace", "Raum", [profile_y(f, _room_volume(level, 0.0, w, d, 0.0, h, beam), 0.0, d)], keys=(ROOM,), predefined_type="SPACE")
    s.volume(ROOM)
    return s


AIR_SPACE = "luftraum"


def air_spaces(level: str) -> Scene:
    """Two-storey hall: the upper storey part of the void is the Luftraum, the gallery and ground floor room are context."""
    s = Scene.new("Luftraum")
    f = s.ifc_file
    w, d, h = 6.0, 4.0, 3.2
    xg = 2.0
    _floor(s, -0.2, -0.2, w, d)
    _floor(s, -0.2, -0.2, xg, d, h, name="Galerie")
    _back_walls(s, w, d, 2 * h)
    _floor(s, -0.2, -0.2, w, d, 2 * h + 0.25, dotted=True, name="Dach")
    s.add("IfcSpace", "Halle-EG", [box_solid(f, 0.0, 0.0, 0.0, w, d, h - 0.25)], predefined_type="SPACE")
    beam = (3.8, 4.2, 2 * h - 0.4)
    s.add("IfcBeam", "Unterzug", [box_solid(f, beam[0], 0.0, beam[2], beam[1], d, 2 * h)], predefined_type="BEAM")
    s.add("IfcSpace", "Luftraum", [profile_y(f, _room_volume(level, xg, w, d, h, 2 * h, beam), 0.0, d)], keys=(AIR_SPACE,), predefined_type="SPACE")
    s.volume(AIR_SPACE)
    return s


# ---------------------------------------------------------------------------
# Gebäudetechnik, Umgebung, Infrastruktur
# ---------------------------------------------------------------------------

CABLE_TRAY = "kabeltrasse"


def _u_section(y: float, z: float, width: float, height: float, t: float = 0.012) -> list[tuple[float, float]]:
    """Open-top tray section (y, z) centred on ``y`` with its floor at ``z``."""
    a, b = y - width / 2, y + width / 2
    return [(a, z), (b, z), (b, z + height), (b - t, z + height), (b - t, z + t), (a + t, z + t), (a + t, z + height), (a, z + height)]


def cable_trays(level: str) -> Scene:
    """hoch: every tray; mitte: trays from 100 mm width only, narrow trays dotted. No cables on any level."""
    s = Scene.new("Kabeltrassen")
    f = s.ifc_file
    w, d, h, zt = 6.0, 4.0, 3.0, 2.6
    _floor(s, -0.2, -0.2, w, d)
    _back_walls(s, w, d, h)
    _floor(s, -0.2, -0.2, w, d, h + 0.25, dotted=True, name="Rohdecke")
    wide = [profile_x(f, _u_section(0.45, zt, 0.4, 0.1), 0.0, w), profile_x(f, _u_section(1.1, zt, 0.2, 0.08), 0.0, w)]
    s.add("IfcCableCarrierSegment", "Kabeltrasse breit", wide, keys=(CABLE_TRAY,), predefined_type="CABLETRAYSEGMENT")
    narrow = [
        profile_y(f, [(x - 0.03, zt - 0.25), (x + 0.03, zt - 0.25), (x + 0.03, zt - 0.2), (x - 0.03, zt - 0.2)], 0.7, d - 0.4)
        for x in (1.5, 3.0, 4.5)
    ]
    if level == HOCH:
        s.add("IfcCableCarrierSegment", "Kabelkanal schmal", narrow, keys=(CABLE_TRAY,), predefined_type="CABLETRUNKINGSEGMENT")
    else:
        s.add("IfcCableCarrierSegment", "Kabelkanal schmal", narrow, predefined_type="CABLETRUNKINGSEGMENT", dotted=True)
    return s


TERRAIN = "gelaende"
_TERRAIN_TOP = [(0.0, 0.25), (1.5, 0.45), (3.0, 0.75), (4.0, 0.8)]
_TERRAIN_SURFACE_THICKNESS = 0.04


def _terrain_surface(
    f: ifcopenshell.file, top: Sequence[Sequence[float]], y0: float, y1: float
) -> ifcopenshell.entity_instance:
    """Thin Geländeoberfläche along ``top`` (x, z) extruded in Y — area, not volume."""
    t = _TERRAIN_SURFACE_THICKNESS
    section = [(float(x), float(z)) for x, z in top]
    section += [(float(x), float(z) - t) for x, z in reversed(top)]
    return profile_y(f, section, y0, y1)


def terrain(level: str) -> Scene:
    """Green slope, retaining wall, hard paved square and a pond.
    mitte: one terrain surface area, no surface types and no break edges;
    hoch: one surface per surface type with sharp break edges at the retaining wall and the kerb."""
    s = Scene.new("Gelaende", storey_name="Terrain")
    f = s.ifc_file
    d, z0 = 7.0, -0.6
    if level != HOCH:
        top = [*_TERRAIN_TOP, (5.2, 0.1), (7.6, 0.1), (9.0, -0.3), (11.0, -0.3)]
        s.add(
            "IfcGeographicElement",
            "Gelaende",
            [_terrain_surface(f, top, 0.0, d)],
            keys=(TERRAIN,),
            predefined_type="TERRAIN",
        )
        return s
    s.add("IfcWall", "Stuetzmauer", [box_solid(f, 4.0, 0.0, z0, 4.25, d, 0.85)], predefined_type="SOLIDWALL")
    s.add("IfcCivilElement", "Randstein", [box_solid(f, 7.75, 0.0, -0.1, 7.9, d, 0.12)], object_type="Randstein")
    green = [*_TERRAIN_TOP]
    hard = [(4.25, 0.1), (7.75, 0.1)]
    water = [(7.9, -0.05), (8.3, -0.3), (11.0, -0.3)]
    for name, top in (("Gruenflaeche", green), ("Hartflaeche", hard), ("Wasserflaeche", water)):
        s.add(
            "IfcGeographicElement",
            name,
            [_terrain_surface(f, top, 0.0, d)],
            keys=(TERRAIN,),
            predefined_type="TERRAIN",
        )
    return s


SURROUNDING = "umgebungsgebaeude"
_HOUSES = ((0.0, 0.0, 6.0, 4.0, 3.0), (9.0, 1.0, 14.0, 5.0, 3.0), (2.0, 8.0, 7.0, 12.0, 6.0))


def surrounding_buildings(level: str) -> Scene:
    """Three neighbouring houses. mitte: simple gable volumes; hoch: walls, roof and windows as separate parts."""
    s = Scene.new("Umgebungsgebaeude", storey_name="Terrain")
    f = s.ifc_file
    s.add("IfcGeographicElement", "Terrain", [box_solid(f, -2.0, -2.0, -0.2, 16.0, 14.0, 0.0)], predefined_type="TERRAIN", dotted=True)
    for i, (x0, y0, x1, y1, eave) in enumerate(_HOUSES):
        ridge, xm = eave + 1.6, (x0 + x1) / 2
        gable = [(x0, 0.0), (x1, 0.0), (x1, eave), (xm, ridge), (x0, eave)]
        if level != HOCH:
            s.add("IfcBuildingElementProxy", f"Haus-{i}", [profile_y(f, gable, y0, y1)], keys=(SURROUNDING,), object_type="Umgebungsgebaeude")
            continue
        walls = [(x0, 0.0), (x1, 0.0), (x1, eave), (xm, ridge - 0.25), (x0, eave)]
        t, o = 0.2, 0.3
        left = [(x0 - o, eave - 0.15), (xm, ridge - 0.15 + t), (xm, ridge + t), (x0 - o, eave - 0.15 + t)]
        right = [(xm, ridge - 0.15 + t), (x1 + o, eave - 0.15), (x1 + o, eave - 0.15 + t), (xm, ridge + t)]
        windows = []
        for z in (0.9, eave - 1.3) if eave > 4 else (0.9,):
            for wx in (x0 + 1.0, xm + 0.6):
                windows += [box_solid(f, wx, y0 - 0.05, z, wx + 1.0, y0, z + 1.1), box_solid(f, wx, y1, z, wx + 1.0, y1 + 0.05, z + 1.1)]
            for wy in (y0 + 0.8, y1 - 1.8):
                windows += [box_solid(f, x0 - 0.05, wy, z, x0, wy + 1.0, z + 1.1), box_solid(f, x1, wy, z, x1 + 0.05, wy + 1.0, z + 1.1)]
        s.add("IfcBuildingElementProxy", f"Fassade-{i}", [profile_y(f, walls, y0, y1)], keys=(SURROUNDING,), object_type="Umgebungsgebaeude")
        s.add("IfcBuildingElementProxy", f"Dach-{i}", [profile_y(f, left, y0 - o, y1 + o), profile_y(f, right, y0 - o, y1 + o)], keys=(SURROUNDING,), object_type="Umgebungsgebaeude")
        s.add("IfcBuildingElementProxy", f"Fenster-{i}", windows, keys=(SURROUNDING,), object_type="Umgebungsgebaeude")
    return s


FENCE = "zaun"
_FENCE_POSTS = (0.0, 2.5, 5.0, 7.5, 10.5, 13.0, 15.5)
_GATE = (7.5, 10.5)


def fences(level: str) -> Scene:
    """Fence with a gate gap (gate itself is its own element, context).
    mitte: one panel per run along the fence axis; hoch: posts in real position, rails, infill as a thin surface."""
    s = Scene.new("Zaun", storey_name="Terrain")
    f = s.ifc_file
    y, h = 2.0, 1.8
    s.add("IfcGeographicElement", "Terrain", [box_solid(f, -1.0, 0.0, -0.2, 16.5, 4.0, 0.0)], predefined_type="TERRAIN")
    s.add("IfcDoor", "Zauntor", [box_solid(f, _GATE[0] + 0.05, y - 0.02, 0.05, _GATE[1] - 0.05, y + 0.02, h - 0.1)], object_type="Zauntor")
    runs = ((_FENCE_POSTS[0], _GATE[0]), (_GATE[1], _FENCE_POSTS[-1]))
    if level != HOCH:
        panels = [box_solid(f, a, y - 0.01, 0.0, b, y + 0.01, h) for a, b in runs]
        s.add("IfcRailing", "Zaun", panels, keys=(FENCE,), object_type="Zaun")
        return s
    parts = [box_solid(f, x - 0.04, y - 0.04, 0.0, x + 0.04, y + 0.04, h + 0.1) for x in _FENCE_POSTS]
    for a, b in runs:
        parts.append(box_solid(f, a + 0.04, y - 0.02, h - 0.08, b - 0.04, y + 0.02, h - 0.02))
        parts.append(box_solid(f, a + 0.04, y - 0.02, 0.1, b - 0.04, y + 0.02, 0.16))
        parts.append(box_solid(f, a + 0.04, y - 0.004, 0.16, b - 0.04, y + 0.004, h - 0.08))
    s.add("IfcRailing", "Zaun", parts, keys=(FENCE,), object_type="Zaun")
    return s


TRAFFIC_AREA = "verkehrsflaeche"


def _curve(r: float, a0: float, a1: float, n: int = 10) -> list[tuple[float, float]]:
    return [(r * math.cos(a0 + (a1 - a0) * i / n), r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def traffic_areas(level: str) -> Scene:
    """Curved street with sidewalk and square.
    mitte: one flat body, sidewalk not separated; hoch: Fahrbahn, Trottoir and Platz separate, kerbs as own elements."""
    s = Scene.new("Verkehrsflaechen", storey_name="Terrain")
    f = s.ifc_file
    a0, a1 = math.radians(200), math.radians(260)
    r0, r1, r2 = 20.0, 26.5, 28.5
    s.add("IfcGeographicElement", "Terrain", [prism(f, [*_curve(r0 - 3.0, a0, a1), *reversed(_curve(r2 + 3.0, a0, a1))], -0.6, -0.15)], predefined_type="TERRAIN", dotted=True)
    plaza = [(-24.0, -24.0), (-30.5, -12.0), (-35.0, -14.0), (-31.0, -26.0)]
    road = [*_curve(r0, a0, a1), *reversed(_curve(r1, a0, a1))]
    walk = [*_curve(r1 + 0.15, a0, a1), *reversed(_curve(r2, a0, a1))]
    if level != HOCH:
        whole = [*_curve(r0, a0, a1, 4), *reversed(_curve(r2, a0, a1, 4))]
        s.add("IfcCivilElement", "Verkehrsflaeche", [prism(f, whole, -0.15, 0.0), prism(f, plaza, -0.15, 0.0)], keys=(TRAFFIC_AREA,), object_type="Verkehrsflaeche")
        return s
    s.add("IfcCivilElement", "Fahrbahn", [prism(f, road, -0.15, 0.0)], keys=(TRAFFIC_AREA,), object_type="Verkehrsflaeche")
    s.add("IfcCivilElement", "Trottoir", [prism(f, walk, -0.15, 0.12)], keys=(TRAFFIC_AREA,), object_type="Verkehrsflaeche")
    s.add("IfcCivilElement", "Platz", [prism(f, plaza, -0.15, 0.12)], keys=(TRAFFIC_AREA,), object_type="Verkehrsflaeche")
    s.add("IfcCivilElement", "Randstein", [prism(f, [*_curve(r1, a0, a1), *reversed(_curve(r1 + 0.15, a0, a1))], -0.3, 0.14)], object_type="Randstein")
    return s


MANHOLE = "schacht"


def manholes(level: str) -> Scene:
    """Round manhole below a paved surface (dotted).
    mitte: cover at the surface only, shaft dotted; hoch: shaft body down to the documented invert."""
    s = Scene.new("Schaechte", storey_name="Terrain")
    f = s.ifc_file
    s.add("IfcCivilElement", "Belag", [box_solid(f, -1.2, -1.2, -0.25, 1.2, 1.2, 0.0)], object_type="Verkehrsflaeche", dotted=True)
    cover = vertical_cylinder_solid(f, 0.0, 0.0, -0.08, 0.36, 0.1, segments=28)
    shaft = [
        vertical_cylinder_solid(f, 0.0, 0.0, -0.6, 0.42, 0.52, segments=28),
        vertical_cylinder_solid(f, 0.0, 0.0, -2.4, 0.62, 1.8, segments=28),
        vertical_cylinder_solid(f, 0.0, 0.0, -2.6, 0.72, 0.2, segments=28),
    ]
    if level == HOCH:
        s.add("IfcDistributionChamberElement", "Schacht", [cover, *shaft], keys=(MANHOLE,), predefined_type="MANHOLE")
        return s
    s.add("IfcDistributionChamberElement", "Schachtdeckel", [cover], keys=(MANHOLE,), predefined_type="MANHOLE")
    s.add("IfcDistributionChamberElement", "Schachtkoerper", shaft, predefined_type="MANHOLE", dotted=True)
    return s


CAVERN = "kaverne"


def _cavern_section(width: float, wall: float, segments: int = 14) -> list[tuple[float, float]]:
    """Standard cross-section (y, z): flat invert, vertical walls up to ``wall``, semicircular vault."""
    r = width / 2
    vault = [(r * math.cos(math.pi * i / segments), wall + r * math.sin(math.pi * i / segments)) for i in range(segments + 1)]
    return [(-r, 0.0), (r, 0.0), *vault[:-1], (-r, wall)]


def _cavern_shell(f: ifcopenshell.file, x0: float, x1: float, width: float, wall: float, t: float = 0.5) -> ifcopenshell.entity_instance:
    outer = [(y, z - t) if z == 0.0 else (y, z) for y, z in _cavern_section(width + 2 * t, wall)]
    return _cut(f, profile_x(f, outer, x0, x1), profile_x(f, _cavern_section(width, wall), x0 - 0.1, x1 + 0.1))


def caverns(level: str) -> Scene:
    """Rock surface of a cavern as a shell around the void.
    mitte: one idealised section extruded along the axis, one niche over 1 m; hoch: section re-derived every 5 m, small niches too."""
    s = Scene.new("Kaverne", storey_name="Terrain")
    f = s.ifc_file
    length = 20.0
    if level == HOCH:
        sections = ((0.0, 5.0, 8.0, 3.0), (5.0, 10.0, 8.4, 3.2), (10.0, 15.0, 7.8, 2.9), (15.0, 20.0, 8.2, 3.1))
        niches = [(3.0, 4.6, 1.2), (12.0, 12.6, 0.4), (17.0, 17.5, 0.35)]
    else:
        sections = ((0.0, length, 8.0, 3.0),)
        niches = [(3.0, 4.6, 1.2)]
    parts = []
    for x0, x1, width, wall in sections:
        half = width / 2
        local = [n for n in niches if x0 <= n[0] < x1]
        cutters = [box_solid(f, n0, half - 0.1, 0.0, n1, half + depth, 2.0) for n0, n1, depth in local]
        parts.append(_cut(f, _cavern_shell(f, x0, x1, width, wall), *cutters))
        for n0, n1, depth in local:
            pocket = box_solid(f, n0 - 0.5, half + 0.5, -0.5, n1 + 0.5, half + depth + 0.5, 2.5)
            parts.append(_cut(f, pocket, box_solid(f, n0, half, 0.0, n1, half + depth, 2.0)))
    _add(s, "IfcCivilElement", "Kaverne", parts, keys=(CAVERN,), object_type="Kaverne")
    return s


# Bestand element family → (scene builder, accented key).
_FAMILIES = {
    "wande": (walls, WALL),
    "fenster-oberlichter": (windows, WINDOW),
    "tur-tor-revisionsoffnung": (doors, DOOR),
    "fassade": (facade, FACADE),
    "wandsystem-innen": (wall_system_interior, WALL_SYSTEM),
    "dach": (roofs, ROOF),
    "decken-flachdacher": (slabs, _SLAB_KEYS),
    "bodenplatte": (slab_catalog, BASE_SLAB),
    "decke": (slab_catalog, FLOOR_SLAB),
    "flachdach": (slab_catalog, FLAT_ROOF),
    "balkone": (slab_catalog, BALCONY),
    "stutzen": (columns, COLUMN),
    "unter-uberzuge": (beams, BEAM),
    "treppe": (stairs, STAIR),
    "gelander": (railings, RAILING),
    "rampe": (ramps, RAMP),
    "fundamente": (footings, FOOTING),
    "abgehangte-decke": (ceilings, CEILING),
    "mobel": (furniture, FURNITURE),
    "sanitareinrichtung": (sanitary_fixtures, SANITARY),
    "bodenaufbauten": (floor_buildups, FLOOR_BUILDUP),
    "innenraum": (rooms, ROOM),
    "luftraum": (air_spaces, AIR_SPACE),
    "kabeltrassen": (cable_trays, CABLE_TRAY),
    "gelande": (terrain, TERRAIN),
    "umgebungsgebaude": (surrounding_buildings, SURROUNDING),
    "zaun": (fences, FENCE),
    "verkehrsflachen": (traffic_areas, TRAFFIC_AREA),
    "schachte": (manholes, MANHOLE),
    "hohlraum-kaverne": (caverns, CAVERN),
}

# Families framed from the side so their section profile (or beam web) reads.
_CAMERA_DIRECTIONS = {
    "rampe": (0.3, 1.0, 0.2),
    "unter-uberzuge": (0.45, 1.0, 0.3),
    "treppe": (0.35, 1.0, 0.25),
    # Look onto the partition face from inside the room.
    "wandsystem-innen": (0.55, 1.0, 0.25),
}

LOD_CARDS: dict[str, Card] = {
    f"{family}-{level}": Card(build, key, {"level": level}, camera_padding=1.3, camera_direction=_CAMERA_DIRECTIONS.get(family))
    for family, (build, key) in _FAMILIES.items()
    for level in LEVELS
}

def lod_level(card_id: str) -> tuple[str, str] | None:
    """``(family, level)`` of a detail-level card id (``wande-hoch`` → ``("wande", "hoch")``), else None."""
    family, _, level = card_id.rpartition("-")
    return (family, level) if level in LEVELS and family in _FAMILIES else None


def lod_set(family: str) -> list[tuple[str, Card]]:
    """The levels of one family, rendered together at one scale."""
    return [(level, LOD_CARDS[f"{family}-{level}"]) for level in LEVELS]
