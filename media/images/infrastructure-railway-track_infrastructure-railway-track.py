"""Catalog picture and IFC4.3 sample model for INF-RAIL-TRACK (railway track).

Source only: stored next to the preview, never executed by the editor.

Steps
1. build_svg(): catalog card (1024 x 1024, light grey, context white with black
   edges, rails highlighted) with the IFC4.3 tree in the top-left corner
   (IfcProject > IfcSite > IfcRailway > IfcRailwayPart > IfcRail).
2. build_ifc(): writes the matching IFC4X3 sample model from the same PARTS
   (rails as IfcRail/RAIL, sleepers as IfcTrackElement/SLEEPER, ballast as
   IfcCourse/BALLASTBED, in an IfcRailwayPart/TRACK under IfcRailway).
PARTS also work as input for Elementplan draw_element (highlight = HIGHLIGHT).

Usage: python infrastructure-railway-track.py out.svg out.ifc
"""
import sys

# Standard gauge 1.435 m, UIC 60 rail approx. 0.072 x 0.172 m, sleeper 2.6 m.
GAUGE, RAIL_W, RAIL_H = 1.435, 0.07, 0.172
SLEEPER_L, SLEEPER_W, SLEEPER_H, SLEEPER_PITCH = 2.6, 0.26, 0.17, 0.6

PARTS = [
    {"id": "ballast", "type": "box", "name": "Schotterbett", "x": -0.3, "y": -1.0125, "z": -0.3,
     "length": 4.6, "width": 3.6, "height": 0.3},
    *[{"id": f"sleeper-{i + 1}", "type": "box", "name": "Schwelle", "x": 0.2 + i * SLEEPER_PITCH,
       "y": -0.5125, "z": 0, "length": SLEEPER_W, "width": SLEEPER_L, "height": SLEEPER_H} for i in range(6)],
    {"id": "rail-left", "type": "box", "name": "Schiene", "x": -0.2, "y": 0, "z": 0.17,
     "length": 4.4, "width": RAIL_W, "height": RAIL_H},
    {"id": "rail-right", "type": "box", "name": "Schiene", "x": -0.2, "y": GAUGE + RAIL_W, "z": 0.17,
     "length": 4.4, "width": RAIL_W, "height": RAIL_H},
]
HIGHLIGHT = ["rail-left", "rail-right"]

BG, ORANGE = (237, 237, 237), (242, 106, 41)
TREE = [(0, "IfcProject"), (1, "IfcSite"), (2, "IfcRailway"), (3, "IfcRailwayPart"), (4, "IfcRail")]
EXTRA = ["IfcSystem", "IfcZone"]  # dashed links from IfcProject, as in the catalog style


def build_svg(out_svg, size=1024):
    """Vector catalog picture: same parts, camera from +x/+y/above, IFC4.3 tree top-left."""
    import math
    c30, s30 = math.cos(math.radians(30)), math.sin(math.radians(30))

    def proj(x, y, z):  # isometric view seen from +x, +y, above
        return ((y - x) * c30, (x + y) * s30 - z * 1.0)

    faces = []
    order = sorted(PARTS, key=lambda p: (p["z"], p["x"] + p["y"]))
    for p in order:
        x0, y0, z0 = p["x"], p["y"], p["z"]
        x1, y1, z1 = x0 + p["length"], y0 + p["width"], z0 + p["height"]
        hl = p["id"] in HIGHLIGHT
        for quad in (
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],  # +x face
            [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],  # +y face
            [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],  # top
        ):
            faces.append(([proj(*v) for v in quad], hl))
    xs = [pt[0] for f, _ in faces for pt in f]
    ys = [pt[1] for f, _ in faces for pt in f]
    # fit the drawing into the lower 2/3 of the card, leaving the tree area free
    box_l, box_t, box_w, box_h = 60, 340, size - 120, size - 400
    k = min(box_w / (max(xs) - min(xs)), box_h / (max(ys) - min(ys)))
    ox = box_l + (box_w - k * (max(xs) - min(xs))) / 2 - k * min(xs)
    oy = box_t + (box_h - k * (max(ys) - min(ys))) / 2 - k * min(ys)
    hexc = lambda c: "#%02x%02x%02x" % c
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">',
           f'<rect width="{size}" height="{size}" fill="{hexc(BG)}"/>',
           '<g stroke="#000" stroke-width="2" stroke-linejoin="round">']
    for pts, hl in faces:
        d = " ".join(f"{ox + k * px:.1f},{oy + k * py:.1f}" for px, py in pts)
        out.append(f'<polygon points="{d}" fill="{hexc(ORANGE) if hl else "#fff"}"/>')
    out.append("</g>")
    # IFC tree
    top, step, indent, bh = 27, 40, 26, 28
    out.append('<g font-family="DejaVu Sans, Arial, sans-serif" font-size="19" stroke-width="1.5">')
    rows = TREE + [(1, n) for n in EXTRA]
    for i, (lvl, name) in enumerate(rows):
        x0, y0 = 26 + indent * lvl, top + step * i
        if i:
            px = (26 + indent * (0 if i >= len(TREE) else lvl - 1)) + 13
            py0 = top + step * (0 if i >= len(TREE) else i - 1) + bh
            dash = ' stroke-dasharray="4 4"' if i >= len(TREE) else ""
            out.append(f'<path d="M{px},{py0} V{y0 + bh / 2} H{x0}" fill="none" stroke="#000"{dash}/>')
        hl = name == "IfcRail"
        w = 10.4 * len(name) + 14
        out.append(f'<rect x="{x0}" y="{y0}" width="{w:.0f}" height="{bh}" rx="3" '
                   f'fill="{hexc(ORANGE) if hl else "#fff"}" stroke="#000"/>')
        out.append(f'<text x="{x0 + 8}" y="{y0 + 20}" fill="{"#fff" if hl else "#000"}">{name}</text>')
    out.append("</g></svg>")
    open(out_svg, "w").write("\n".join(out))


def build_ifc(out_ifc):
    import ifcopenshell
    import ifcopenshell.api as api

    m = ifcopenshell.file(schema="IFC4X3_ADD2")
    project = api.run("root.create_entity", m, ifc_class="IfcProject", name="pragmaticBIM INF-RAIL-TRACK")
    api.run("unit.assign_unit", m)
    ctx = api.run("context.add_context", m, context_type="Model")
    body = api.run("context.add_context", m, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", m, ifc_class="IfcSite", name="Site")
    railway = api.run("root.create_entity", m, ifc_class="IfcRailway", name="Railway")
    part = api.run("root.create_entity", m, ifc_class="IfcRailwayPart", name="Track section",
                   predefined_type="TRACK")
    part.UsageType = "LONGITUDINAL"
    api.run("aggregate.assign_object", m, products=[site], relating_object=project)
    api.run("aggregate.assign_object", m, products=[railway], relating_object=site)
    api.run("aggregate.assign_object", m, products=[part], relating_object=railway)

    def block(cls, name, ptype, x, y, z, length, width, height):
        el = api.run("root.create_entity", m, ifc_class=cls, name=name, predefined_type=ptype)
        api.run("spatial.assign_container", m, products=[el], relating_structure=part)
        import numpy as np
        mat = np.eye(4)
        mat[:3, 3] = (x, y, z)
        api.run("geometry.edit_object_placement", m, product=el, matrix=mat, is_si=True)
        rep = api.run("geometry.add_wall_representation", m, context=body,
                      length=length, height=height, thickness=width)
        api.run("geometry.assign_representation", m, product=el, representation=rep)
        return el

    for p in PARTS:
        args = (p["x"], p["y"], p["z"], p["length"], p["width"], p["height"])
        if p["id"].startswith("rail"):
            rail = block("IfcRail", "Schiene", "RAIL", *args)
            api.run("attribute.edit_attributes", m, product=rail, attributes={"ObjectType": None})
        elif p["id"].startswith("sleeper"):
            block("IfcTrackElement", "Schwelle", "SLEEPER", *args)
        else:
            block("IfcCourse", "Schotterbett", "BALLASTBED", *args)
    m.write(out_ifc)


if __name__ == "__main__":
    out_svg, out_ifc = sys.argv[1:3]
    build_svg(out_svg)
    build_ifc(out_ifc)
