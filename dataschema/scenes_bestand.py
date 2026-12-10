"""Vignettes for arma-master-bestandsaufnahme elements without a Reference picture.

Gebäudetechnik: a plant room with a manifold, meter, strainer and sprinkler valve station,
a house connection with water meter and a duct run with silencer and flexible connection.
Umgebung / Infrastruktur: forest surface, outdoor benches, railway (track bed and rails) and kerbs.
Each scene carries several accent keys; one card per key highlights one element.
"""

from __future__ import annotations

import math

from generators.mep_parts import box_solid, duct_solid, pipe_solid, vertical_cylinder_solid

from dataschema.geometry import frustum, prism
from dataschema.scene import Scene
from dataschema.scenes_rooms import corner_room, horizontal_cylinder, polyline_solids

MANIFOLD = "bestand-verteiler"
METER = "bestand-zaehler"
STRAINER = "bestand-zubehoer"
SPRINKLER_STATION = "bestand-sprinklerzentrale"
HOUSE_CONNECTION = "bestand-hausanschluss"
SILENCER = "bestand-schalldaempfer"
FLEX_DUCT = "bestand-flexrohr"
FOREST = "bestand-waldflaeche"
BENCH = "bestand-sitzbank"
TRACK_BED = "bestand-bahntrassee"
RAILS = "bestand-gleise"
KERB = "bestand-randstein"

_HEADER_Z = 1.3


def plant_room() -> Scene:
    """Manifold with four valved branches, a flow meter and strainer on the supply line, sprinkler valve station."""
    s = corner_room("Technikraum", width=5.0, depth=3.0)
    f = s.ifc_file
    y = 0.35
    header = [horizontal_cylinder(f, 0.6, 2.6, y, _HEADER_Z, 0.1, segments=18)]
    header += [horizontal_cylinder(f, x0, x1, y, _HEADER_Z, 0.11, segments=18) for x0, x1 in ((0.58, 0.62), (2.58, 2.62))]
    s.add("IfcPipeFitting", "Verteiler", header, keys=(MANIFOLD,), predefined_type="JUNCTION", object_type="Verteiler")
    branches, valves = [], []
    for x in (0.9, 1.4, 1.9, 2.4):
        branches.append(pipe_solid(f, (x, y, _HEADER_Z + 0.1), (x, y, 3.0), 0.035, segments=12))
        valves.append(box_solid(f, x - 0.06, y - 0.06, 1.7, x + 0.06, y + 0.06, 1.82))
        valves.append(pipe_solid(f, (x, y, 1.82), (x, y + 0.16, 1.9), 0.015, segments=8))
    s.add("IfcPipeSegment", "Abgaenge", branches, predefined_type="RIGIDSEGMENT")
    s.add("IfcValve", "Absperrventile", valves, keys=(MANIFOLD,), predefined_type="ISOLATING")
    supply = polyline_solids(f, [(2.6, y, _HEADER_Z), (3.9, y, _HEADER_Z), (3.9, y, 3.0)], 0.05, segments=12)
    s.add("IfcPipeSegment", "Zuleitung", supply, predefined_type="RIGIDSEGMENT")
    s.add("IfcFlowMeter", "Waermezaehler", [box_solid(f, 2.85, y - 0.1, _HEADER_Z - 0.09, 3.15, y + 0.1, _HEADER_Z + 0.09), box_solid(f, 2.92, y - 0.08, _HEADER_Z + 0.09, 3.08, y + 0.06, _HEADER_Z + 0.22)], keys=(METER,), predefined_type="ENERGYMETER")
    strainer = [horizontal_cylinder(f, 3.4, 3.65, y, _HEADER_Z, 0.075, segments=14), pipe_solid(f, (3.55, y, _HEADER_Z), (3.62, y, _HEADER_Z - 0.2), 0.045, segments=12)]
    s.add("IfcPipeFitting", "Schmutzfaenger", strainer, keys=(STRAINER,), predefined_type="OBSTRUCTION", object_type="Schmutzfaenger")
    sx, sy = 4.4, 0.45
    station = [
        vertical_cylinder_solid(f, sx, sy, 0.0, 0.09, 3.0, segments=14),
        vertical_cylinder_solid(f, sx, sy, 0.7, 0.16, 0.45, segments=18),
        box_solid(f, sx - 0.12, sy + 0.12, 0.8, sx + 0.12, sy + 0.3, 1.05),
        vertical_cylinder_solid(f, sx, sy, 1.45, 0.13, 0.18, segments=16),
        box_solid(f, sx - 0.25, sy + 0.18, 1.5, sx - 0.05, sy + 0.24, 1.75),
    ]
    s.add("IfcValve", "Alarmventilstation", station, keys=(SPRINKLER_STATION,), predefined_type="USERDEFINED", object_type="Sprinklerzentrale")
    return s


def house_connection() -> Scene:
    """Water service pipe through the back wall with stop valves, filter and water meter."""
    s = corner_room("Hausanschluss", width=3.0, depth=2.5)
    f = s.ifc_file
    y, z = 0.25, 0.9
    s.add("IfcGeographicElement", "Erdreich", [box_solid(f, -0.2, -1.6, -1.2, 3.0, -0.2, 0.0)], predefined_type="TERRAIN", dotted=True)
    parts = polyline_solids(f, [(0.8, -1.5, -0.6), (0.8, y, -0.6), (0.8, y, z), (2.6, y, z), (2.6, y, 2.6)], 0.035, segments=12)
    parts += [
        box_solid(f, 0.72, y - 0.08, z - 0.08, 0.88, y + 0.08, z + 0.08),
        horizontal_cylinder(f, 1.05, 1.25, y, z, 0.06, segments=12),
        pipe_solid(f, (1.15, y, z + 0.06), (1.15, y, z + 0.16), 0.012, segments=8),
        box_solid(f, 1.45, y - 0.09, z - 0.08, 1.75, y + 0.09, z + 0.08),
        vertical_cylinder_solid(f, 1.6, y, z + 0.08, 0.08, 0.07, segments=16),
        horizontal_cylinder(f, 1.95, 2.15, y, z, 0.06, segments=12),
        pipe_solid(f, (2.05, y, z + 0.06), (2.05, y, z + 0.16), 0.012, segments=8),
        vertical_cylinder_solid(f, 2.35, y, z - 0.3, 0.07, 0.25, segments=14),
    ]
    s.add("IfcFlowMeter", "Hausanschluss Wasserzaehler", parts, keys=(HOUSE_CONNECTION,), predefined_type="WATERMETER")
    return s


def duct_run() -> Scene:
    """Supply duct under the ceiling: silencer section, branch with flexible connection to a ceiling diffuser."""
    s = corner_room("Lueftung", width=5.0, depth=3.0)
    f = s.ifc_file
    y, z = 0.55, 2.55
    s.add("IfcSlab", "Rohdecke", [box_solid(f, -0.2, -0.2, 3.0, 5.0, 3.0, 3.25)], predefined_type="FLOOR", dotted=True)
    s.add("IfcDuctSegment", "Kanal", [duct_solid(f, (0.0, y, z), (1.2, y, z), 0.5, 0.3), duct_solid(f, (2.6, y, z), (5.0, y, z), 0.5, 0.3)], predefined_type="RIGIDSEGMENT")
    silencer = [
        duct_solid(f, (1.2, y, z), (1.35, y, z), 0.56, 0.36),
        duct_solid(f, (1.35, y, z), (2.45, y, z), 0.7, 0.4),
        duct_solid(f, (2.45, y, z), (2.6, y, z), 0.56, 0.36),
    ]
    s.add("IfcDuctSilencer", "Schalldaempfer", silencer, keys=(SILENCER,), predefined_type="RECTANGULAR")
    tx, ty, tz = 3.9, 1.9, 2.25
    s.add("IfcDuctFitting", "Abzweig", [duct_solid(f, (tx, y + 0.25, z), (tx, y + 0.4, z), 0.2, 0.2)], predefined_type="JUNCTION")
    flex = polyline_solids(f, [(tx, y + 0.4, z), (tx + 0.05, y + 0.8, z - 0.02), (tx - 0.05, ty - 0.35, z - 0.04), (tx, ty - 0.05, z - 0.1), (tx, ty, tz + 0.1)], 0.1, segments=16)
    s.add("IfcDuctSegment", "Flexrohr", flex, keys=(FLEX_DUCT,), predefined_type="FLEXIBLESEGMENT")
    diffuser = [box_solid(f, tx - 0.3, ty - 0.3, tz - 0.03, tx + 0.3, ty + 0.3, tz), box_solid(f, tx - 0.2, ty - 0.2, tz, tx + 0.2, ty + 0.2, tz + 0.12)]
    s.add("IfcAirTerminal", "Deckendurchlass", diffuser, predefined_type="DIFFUSER")
    return s


def _tree(f, x: float, y: float, height: float = 6.0, crown: float = 1.6) -> list:
    trunk_top = height * 0.25
    return [
        vertical_cylinder_solid(f, x, y, 0.0, 0.15, trunk_top, segments=10),
        frustum(f, x, y, height, trunk_top, (0.05, 0.05), (crown, crown)),
    ]


_FOREST_EDGE = [(6.0, 0.0), (18.0, 0.0), (18.0, 12.0), (9.0, 12.0), (7.5, 9.5), (5.0, 8.0), (4.5, 5.0), (5.5, 2.5)]


def forest() -> Scene:
    """Closed forest as one surface along its edge; the trees inside are only indicated, a single tree stands outside."""
    s = Scene.new("Waldflaeche", storey_name="Terrain")
    f = s.ifc_file
    s.add("IfcGeographicElement", "Terrain", [box_solid(f, -2.0, -1.0, -0.3, 18.0, 12.0, 0.0)], predefined_type="TERRAIN")
    s.add("IfcGeographicElement", "Waldflaeche", [prism(f, _FOREST_EDGE, 0.0, 0.08)], keys=(FOREST,), predefined_type="USERDEFINED", object_type="Waldflaeche")
    inside = [(9.0, 3.0), (14.0, 3.5), (11.0, 7.5), (15.5, 9.5)]
    trees = [solid for x, y in inside for solid in _tree(f, x, y, 7.0, 1.4)]
    s.add("IfcGeographicElement", "Waldbaeume", trees, predefined_type="USERDEFINED", object_type="Baum", dotted=True)
    s.add("IfcGeographicElement", "Einzelbaum", _tree(f, 1.0, 4.0), predefined_type="USERDEFINED", object_type="Baum")
    return s


def _bench(f, x0: float, y0: float, length: float = 1.8) -> list:
    x1 = x0 + length
    legs = [box_solid(f, x, y0, 0.0, x + 0.12, y0 + 0.5, 0.42) for x in (x0 + 0.15, x1 - 0.27)]
    seat = box_solid(f, x0, y0, 0.42, x1, y0 + 0.45, 0.47)
    back = [box_solid(f, x, y0 + 0.45, 0.42, x + 0.08, y0 + 0.53, 0.85) for x in (x0 + 0.17, x1 - 0.25)]
    rest = box_solid(f, x0, y0 + 0.47, 0.6, x1, y0 + 0.52, 0.85)
    return [*legs, seat, *back, rest]


def outdoor_furniture() -> Scene:
    """Two fixed benches with seat and backrest on a paved square."""
    s = Scene.new("Ausstattung Aussenraum", storey_name="Terrain")
    f = s.ifc_file
    s.add("IfcCivilElement", "Platz", [box_solid(f, 0.0, 0.0, -0.15, 6.0, 3.0, 0.0)], object_type="Verkehrsflaeche")
    s.add("IfcFurniture", "Sitzbank", [*_bench(f, 0.6, 0.6), *_bench(f, 3.4, 0.6)], keys=(BENCH,), predefined_type="USERDEFINED", object_type="Sitzbank")
    return s


def _arc(r: float, a0: float, a1: float, n: int = 16) -> list[tuple[float, float]]:
    return [(r * math.cos(a0 + (a1 - a0) * i / n), r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def _band(r0: float, r1: float, a0: float, a1: float, n: int = 16) -> list[tuple[float, float]]:
    return [*_arc(r0, a0, a1, n), *reversed(_arc(r1, a0, a1, n))]


def railway() -> Scene:
    """Curved single track: flat track bed body, sleepers (context), two rails with a simplified profile."""
    s = Scene.new("Bahnanlage", storey_name="Terrain")
    f = s.ifc_file
    r, a0, a1 = 30.0, math.radians(258), math.radians(270)
    s.add("IfcGeographicElement", "Terrain", [prism(f, _band(r - 4.0, r + 4.0, a0, a1), -0.9, -0.5)], predefined_type="TERRAIN", dotted=True)
    s.add("IfcCivilElement", "Bahntrassee", [prism(f, _band(r - 2.2, r + 2.2, a0, a1), -0.5, 0.0)], keys=(TRACK_BED,), object_type="Bahntrassee")
    sleepers = []
    count = int(r * (a1 - a0) / 0.65)
    for i in range(count):
        a = a0 + (a1 - a0) * (i + 0.5) / count
        da = 0.13 / r
        sleepers.append(prism(f, _band(r - 1.3, r + 1.3, a - da, a + da, 1), 0.0, 0.16))
    s.add("IfcCivilElement", "Schwellen", sleepers, object_type="Schwelle")
    rails = []
    for rc in (r - 0.7175, r + 0.7175):
        rails.append(prism(f, _band(rc - 0.075, rc + 0.075, a0, a1, 24), 0.16, 0.18))
        rails.append(prism(f, _band(rc - 0.012, rc + 0.012, a0, a1, 24), 0.18, 0.28))
        rails.append(prism(f, _band(rc - 0.036, rc + 0.036, a0, a1, 24), 0.28, 0.33))
    s.add("IfcCivilElement", "Gleis", rails, keys=(RAILS,), object_type="Gleis")
    return s


def kerbs() -> Scene:
    """Street section: Fahrbahn, kerb, raised Trottoir, edging stone towards the garden."""
    s = Scene.new("Randsteine", storey_name="Terrain")
    f = s.ifc_file
    x1 = 6.0
    s.add("IfcCivilElement", "Fahrbahn", [box_solid(f, 0.0, 0.0, -0.25, x1, 3.0, 0.0)], object_type="Verkehrsflaeche")
    s.add("IfcCivilElement", "Trottoir", [box_solid(f, 0.0, 3.15, -0.15, x1, 5.0, 0.12)], object_type="Verkehrsflaeche")
    s.add("IfcGeographicElement", "Gruenflaeche", [box_solid(f, 0.0, 5.08, -0.25, x1, 6.5, 0.1)], predefined_type="TERRAIN")
    stones = [box_solid(f, 0.0, 3.0, -0.3, x1, 3.15, 0.14), box_solid(f, 0.0, 5.0, -0.25, x1, 5.08, 0.16)]
    s.add("IfcCivilElement", "Randstein", stones, keys=(KERB,), object_type="Randstein")
    return s
