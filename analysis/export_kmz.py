"""Pack the corridor GeoJSON layers into one Google Earth KMZ."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "public" / "data"
OUT = DATA / "att-texas-corridor.kmz"

# KML color is aabbggrr. Line widths are pixels.
LAYERS = [
    ("route.geojson", "Route", "ff111827", None, 3.2, 1),
    ("buffer.geojson", "2,000 ft buffer", "ffb45309", "66f59e0b", 1.4, 1),
    ("counties.geojson", "Counties", "ff894e1d", "334e891d", 1.6, 1),
    ("cities.geojson", "Cities", "ff6e760f", "330f766e", 1.4, 1),
    ("land.geojson", "BLM, BOR, and other land", "ff0953b4", "44b45309", 1.6, 1),
    ("roads-state.geojson", "State roads", "ffd84e1d", None, 2.2, 1),
    ("roads-county.geojson", "County roads", "ff12349a", None, 1.8, 1),
    ("roads-other.geojson", "Other roads", "ff6c7178", None, 1.4, 0),
    ("util-transmission.geojson", "Electric transmission", "ff2626dc", None, 2.4, 1),
    ("util-gas.geojson", "Natural gas", "ff0c58ea", None, 2.2, 1),
    ("util-hgl.geojson", "Gas liquids", "ff048aca", None, 2.2, 1),
    ("util-products.geojson", "Petroleum products", "ffed3c7c", None, 2.2, 1),
    ("util-crude.geojson", "Crude oil", "ff0f3578", None, 2.2, 1),
    ("util-rail.geojson", "Rail", "ff2a0f0f", None, 2.0, 1),
    ("util-local-water.geojson", "City water", "ffc78402", None, 1.6, 1),
    ("util-local-sewer.geojson", "City sewer", "ff0f7c4d", None, 1.5, 1),
    ("util-local-storm.geojson", "City storm", "ffb29108", None, 1.5, 1),
    ("util-local-gas.geojson", "City gas", "ff0762a1", None, 1.6, 1),
    ("util-local-county-water.geojson", "County water", "ffa16903", None, 1.8, 1),
    ("util-local-county-storm.geojson", "County storm", "ff6e760f", None, 1.7, 0),
]


def coord_text(coords) -> str:
    parts = []
    for coord in coords:
        lon = round(float(coord[0]), 6)
        lat = round(float(coord[1]), 6)
        parts.append(f"{lon},{lat}")
    return " ".join(parts)


def geometry_kml(geom: dict) -> str:
    kind = geom.get("type")
    coords = geom.get("coordinates")
    if kind == "Point":
        return f"<Point><coordinates>{coord_text([coords])}</coordinates></Point>"
    if kind == "LineString":
        return f"<LineString><tessellate>1</tessellate><coordinates>{coord_text(coords)}</coordinates></LineString>"
    if kind == "MultiLineString":
        lines = "".join(
            f"<LineString><tessellate>1</tessellate><coordinates>{coord_text(line)}</coordinates></LineString>"
            for line in coords
        )
        return f"<MultiGeometry>{lines}</MultiGeometry>"
    if kind == "Polygon":
        return polygon_kml(coords)
    if kind == "MultiPolygon":
        return "<MultiGeometry>" + "".join(polygon_kml(poly) for poly in coords) + "</MultiGeometry>"
    if kind == "GeometryCollection":
        return "<MultiGeometry>" + "".join(geometry_kml(child) for child in geom.get("geometries") or []) + "</MultiGeometry>"
    return ""


def polygon_kml(rings) -> str:
    if not rings:
        return ""
    outer = f"<outerBoundaryIs><LinearRing><coordinates>{coord_text(rings[0])}</coordinates></LinearRing></outerBoundaryIs>"
    holes = "".join(
        f"<innerBoundaryIs><LinearRing><coordinates>{coord_text(ring)}</coordinates></LinearRing></innerBoundaryIs>"
        for ring in rings[1:]
    )
    return f"<Polygon><tessellate>1</tessellate>{outer}{holes}</Polygon>"


def placemark_name(props: dict, folder: str) -> str:
    name = str(props.get("name") or "").strip()
    if name:
        detail = str(props.get("detail") or "").strip()
        jurisdiction = str(props.get("jurisdiction") or "").strip()
        if jurisdiction and jurisdiction not in name:
            return f"{name} — {jurisdiction}"
        if detail and detail not in name and folder in {"Counties", "Cities", "BLM, BOR, and other land"}:
            return name
        return name
    if props.get("feet"):
        return "2,000 ft buffer"
    return folder


def description(props: dict) -> str:
    bits = []
    for key, label in (
        ("detail", None),
        ("jurisdiction", "Jurisdiction"),
        ("kindLabel", "Layer"),
        ("routeMiles", "Route miles"),
        ("stations", "Stations"),
        ("state", "State"),
        ("agency", "Agency"),
        ("group", "Road group"),
    ):
        value = props.get(key)
        if value in (None, "", []):
            continue
        text = str(value)
        bits.append(text if label is None else f"{label}: {text}")
    return "<br/>".join(escape(bit) for bit in bits)


def folder_kml(path: Path, title: str, line: str, fill: str | None, width: float, visible: int) -> tuple[str, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    features = payload.get("features") or []
    style_id = "s" + str(abs(hash(title)) % 10**8)
    poly = f"<PolyStyle><color>{fill or '00000000'}</color></PolyStyle>"
    style = (
        f'<Style id="{style_id}">'
        f"<LineStyle><color>{line}</color><width>{width}</width></LineStyle>"
        f"{poly}"
        "</Style>"
    )
    marks = []
    for feature in features:
        geom = feature.get("geometry")
        if not geom:
            continue
        body = geometry_kml(geom)
        if not body:
            continue
        props = feature.get("properties") or {}
        name = escape(placemark_name(props, title))
        desc = description(props)
        desc_xml = f"<description>{desc}</description>" if desc else ""
        marks.append(f"<Placemark><name>{name}</name>{desc_xml}<styleUrl>#{style_id}</styleUrl>{body}</Placemark>")
    if not marks:
        return "", 0
    folder = (
        f"<Folder><name>{escape(title)}</name><visibility>{visible}</visibility><open>0</open>"
        f"{style}{''.join(marks)}</Folder>"
    )
    return folder, len(marks)


def main() -> None:
    report = json.loads((DATA / "report.json").read_text(encoding="utf-8"))
    miles = report.get("routeMiles")
    folders = []
    counts = []
    for filename, title, line, fill, width, visible in LAYERS:
        path = DATA / filename
        if not path.exists():
            continue
        folder, count = folder_kml(path, title, line, fill, width, visible)
        if folder:
            folders.append(folder)
            counts.append((title, count))
    name = report.get("title") or "Houston Texas 10-1"
    intro = escape(
        f"{name}, {miles} miles, buffered 2,000 feet on each side. "
        "Counties, cities, public land, state and county roads, and published utilities. "
        "This is a desktop screen of published GIS, not an 811 locate."
    )
    kml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<kml xmlns="http://www.opengis.net/kml/2.2">'
        "<Document>"
        f"<name>{escape(name)}</name>"
        f"<description>{intro}</description>"
        "<open>1</open>"
        + "".join(folders)
        + "</Document></kml>"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml.encode("utf-8"))
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")
    for title, count in counts:
        print(f"  {count:6}  {title}")


if __name__ == "__main__":
    main()
