#!/usr/bin/env python3
"""Buffer a route KMZ by 2,000 ft each side and screen public jurisdictions,
roads, and existing utilities.

Lengths are plan lengths in NAD83 / Texas Centric Albers (EPSG:3083).
This is a desktop screen of published GIS, not a survey or an 811 locate.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from pyproj import Transformer
from shapely import make_valid, transform as map_coords, union_all
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
    mapping,
)
from shapely.ops import linemerge
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[1]
BUFFER_FEET = 2000
US_SURVEY_FOOT_M = 1200 / 3937
BUFFER_M = BUFFER_FEET * US_SURVEY_FOOT_M
MILE_M = 1609.344
ACRE_M2 = 4046.8564224
CHUNK_M = 25 * MILE_M

TO_TX = Transformer.from_crs(4326, 3083, always_xy=True)
TO_WGS = Transformer.from_crs(3083, 4326, always_xy=True)

STATE_FIPS = {
    "01": "Alabama",
    "05": "Arkansas",
    "08": "Colorado",
    "22": "Louisiana",
    "28": "Mississippi",
    "35": "New Mexico",
    "40": "Oklahoma",
    "48": "Texas",
}

AGENCIES = {
    "BLM": ("Bureau of Land Management (BLM)", "federal"),
    "USBR": ("Bureau of Reclamation (BOR)", "federal"),
    "USFS": ("US Forest Service", "federal"),
    "NPS": ("National Park Service", "federal"),
    "FWS": ("US Fish and Wildlife Service", "federal"),
    "BIA": ("Bureau of Indian Affairs", "federal"),
    "USACE": ("US Army Corps of Engineers", "federal"),
    "DOD": ("Department of Defense", "federal"),
    "ARMY": ("US Army", "federal"),
    "NAVY": ("US Navy", "federal"),
    "USAF": ("US Air Force", "federal"),
    "USMC": ("US Marine Corps", "federal"),
    "USCG": ("US Coast Guard", "federal"),
    "DOE": ("Department of Energy", "federal"),
    "DOI": ("Department of the Interior", "federal"),
    "DOT": ("Department of Transportation", "federal"),
    "FAA": ("Federal Aviation Administration", "federal"),
    "FHA": ("Federal Highway Administration", "federal"),
    "USDA": ("US Department of Agriculture", "federal"),
    "GSA": ("General Services Administration", "federal"),
    "BOP": ("Bureau of Prisons", "federal"),
    "BPA": ("Bonneville Power Administration", "federal"),
    "NOAA": ("NOAA", "federal"),
    "HHS": ("Health and Human Services", "federal"),
    "USPS": ("US Postal Service", "federal"),
    "VA": ("Department of Veterans Affairs", "federal"),
    "OTHFE": ("Other federal land", "federal"),
    "NTVALL": ("Native allotment", "tribal"),
    "NTVPIC": ("Native village", "tribal"),
    "ST": ("State land", "state"),
    "LG": ("Local government land", "local"),
}
SKIP_AGENCIES = {"PVT", "UND", "", None}

ROAD_CLASS = {
    "IH": ("state", "Interstate"),
    "US": ("state", "US highway"),
    "UA": ("state", "US alternate"),
    "UP": ("state", "US spur"),
    "SH": ("state", "State highway"),
    "SL": ("state", "State loop"),
    "SS": ("state", "State spur"),
    "BI": ("state", "Business interstate"),
    "BU": ("state", "Business route"),
    "BS": ("state", "Business state"),
    "BF": ("state", "Business farm-to-market"),
    "FM": ("state", "Farm to market"),
    "RM": ("state", "Ranch to market"),
    "RR": ("state", "Ranch road"),
    "FS": ("state", "Farm-to-market spur"),
    "RS": ("state", "Ranch-to-market spur"),
    "PR": ("state", "Park road"),
    "RE": ("state", "Recreational road"),
    "TL": ("state", "Toll road"),
    "CR": ("county", "County road"),
    "CS": ("city", "City street"),
    "FD": ("other", "Federal-aid / forest road"),
    "PA": ("other", "Other public road"),
    "PW": ("other", "Private way"),
    "PV": ("other", "Private road"),
}

TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb"
BLM = "https://gis.blm.gov/arcgis/rest/services/lands/BLM_Natl_SMA_Cached_without_PriUnk/MapServer/1/query"
TXDOT = "https://services.arcgis.com/KTcxiTD9dsQw4r7Z/arcgis/rest/services/TxDOT_Roadways/FeatureServer/0/query"
EIA = "https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services"
TRANSMISSION = "https://services1.arcgis.com/Hp6G80Pky0om7QvQ/arcgis/rest/services/Electric_Power_Transmission_Lines/FeatureServer/0/query"
CRUDE = "https://services5.arcgis.com/vNzamREXvX2WcX6d/arcgis/rest/services/EIA_Crude_Oil_Pipeline/FeatureServer/0/query"
RAIL = "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_North_American_Rail_Network_Lines/FeatureServer/0/query"


def log(message: str) -> None:
    print(message, flush=True)


def project(geom, transformer):
    if geom is None or geom.is_empty:
        return geom

    def apply(coords):
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        stacked = np.column_stack((x, y))
        if coords.shape[1] == 3:
            return np.column_stack((stacked, coords[:, 2]))
        return stacked

    return map_coords(geom, apply)


def as_polygons(geom):
    if geom is None or geom.is_empty:
        return []
    kind = geom.geom_type
    if kind == "Polygon":
        return [geom]
    if kind == "MultiPolygon":
        return [child for child in geom.geoms if not child.is_empty]
    if kind == "GeometryCollection":
        polygons = []
        for child in geom.geoms:
            polygons.extend(as_polygons(child))
        return polygons
    return []


def line_parts(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    if geom.geom_type == "MultiLineString":
        return [g for g in geom.geoms if not g.is_empty]
    if geom.geom_type == "GeometryCollection":
        parts = []
        for child in geom.geoms:
            parts.extend(line_parts(child))
        return parts
    return []


def parse_coords(text: str) -> list[tuple[float, float]]:
    points = []
    for token in text.replace("\n", " ").split():
        bits = token.split(",")
        if len(bits) < 2:
            continue
        try:
            lon, lat = float(bits[0]), float(bits[1])
        except ValueError:
            continue
        if -180 <= lon <= 180 and -90 <= lat <= 90:
            points.append((lon, lat))
    return points


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_kml_bytes(data: bytes) -> tuple[str, list[tuple[str, list]], list[dict]]:
    root = ET.fromstring(data)
    title = "Route"
    for child in root.iter():
        if local_name(child.tag) == "name" and child.text and child.text.strip():
            title = child.text.strip()
            break
    lines: list[tuple[str, list]] = []
    markers: list[dict] = []

    def walk(elem, placemark: str | None):
        tag = local_name(elem.tag)
        if tag == "Placemark":
            name = placemark
            for child in list(elem):
                if local_name(child.tag) == "name" and child.text and child.text.strip():
                    name = child.text.strip()
                    break
            for child in list(elem):
                walk(child, name)
            return
        if tag in {"LineString", "LinearRing"}:
            for child in elem.iter():
                if local_name(child.tag) == "coordinates" and child.text:
                    pts = parse_coords(child.text)
                    if len(pts) >= 2:
                        lines.append((placemark or "Route", pts))
                    return
        if tag == "Point":
            for child in elem.iter():
                if local_name(child.tag) == "coordinates" and child.text:
                    pts = parse_coords(child.text)
                    if pts:
                        lon, lat = pts[0]
                        markers.append({"name": placemark or "Marker", "lon": lon, "lat": lat})
                    return
        for child in list(elem):
            walk(child, placemark)

    walk(root, None)
    return title, lines, markers


def load_route_file(path: Path):
    raw = path.read_bytes()
    if path.suffix.lower() == ".kmz" or raw[:2] == b"PK":
        with zipfile.ZipFile(path) as zf:
            kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
            if not kml_names:
                raise SystemExit(f"No KML inside {path.name}")
            # Prefer the main doc.kml, otherwise the largest KML.
            kml_names.sort(key=lambda n: (n.lower() != "doc.kml", -zf.getinfo(n).file_size))
            data = zf.read(kml_names[0])
    else:
        data = raw
    title, lines, markers = read_kml_bytes(data)
    if not lines:
        raise SystemExit(f"{path.name} has no line geometry to buffer.")
    geoms = []
    segments = []
    for name, pts in lines:
        # Drop duplicate consecutive vertices.
        cleaned = [pts[0]]
        for pt in pts[1:]:
            if pt != cleaned[-1]:
                cleaned.append(pt)
        if len(cleaned) < 2:
            continue
        line = LineString(cleaned)
        geoms.append(line)
        segments.append(
            {
                "name": name or "Unnamed segment",
                "miles": round(project(line, TO_TX).length / MILE_M, 2),
            }
        )
    merged = linemerge(geoms)
    if merged.geom_type == "LineString":
        route = merged
    else:
        route = MultiLineString(line_parts(merged) or geoms)
    return title, route, markers, segments


def route_title(title: str, source: Path) -> str:
    text = (title or source.stem).strip()
    for suffix in (".kmz", ".kml"):
        if text.lower().endswith(suffix):
            text = text[: -len(suffix)].strip()
    if text.lower().replace("_", " ") == "houston texas 10-1":
        return "Houston Texas 10-1"
    return text or "Houston Texas 10-1"


def find_kmz(arg: str | None) -> Path:
    if arg:
        path = Path(arg)
        if not path.exists():
            raise SystemExit(f"Route file not found: {path}")
        return path
    roots = [Path("/agent/uploads"), ROOT / "data"]
    found: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        found.extend(root.glob("*.kmz"))
        found.extend(root.glob("*.kml"))
    preferred = [p for p in found if "houston_texas_10-1" in p.name.lower()]
    if not preferred:
        preferred = [
            p
            for p in found
            if "Texas_Path" in p.name or "ATT_Texas" in p.name or "att_texas" in p.name.lower()
        ]
    if preferred:
        return sorted(preferred, key=lambda p: p.stat().st_size, reverse=True)[0]
    if found:
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)[0]
    raise SystemExit(
        "No KMZ or KML found in /agent/uploads or data/. "
        "Pass the route file path as the first argument."
    )


def post_json(url: str, params: dict, timeout: int = 90) -> dict:
    body = urllib.parse.urlencode(params).encode()
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(
                url,
                data=body,
                headers={"User-Agent": "texas-path-corridor/1.0", "Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode())
            if payload.get("error"):
                raise RuntimeError(str(payload["error"]))
            return payload
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last_error}")


def signed_area(ring: list) -> float:
    area = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        area += x1 * y2 - x2 * y1
    return area / 2


def esri_to_geom(geom: dict | None):
    if not geom:
        return None
    if "x" in geom and "y" in geom:
        return Point(geom["x"], geom["y"])
    if "paths" in geom:
        paths = []
        for path in geom["paths"]:
            if len(path) >= 2:
                paths.append(path)
        if not paths:
            return None
        if len(paths) == 1:
            return LineString(paths[0])
        return MultiLineString(paths)
    if "rings" in geom:
        outers = []
        holes = []
        for ring in geom["rings"]:
            if len(ring) < 4:
                continue
            if ring[0] != ring[-1]:
                ring = ring + [ring[0]]
            # Esri outer rings are clockwise (negative shoelace with y-up).
            if signed_area(ring) <= 0:
                outers.append(ring)
            else:
                holes.append(ring)
        if not outers and holes:
            outers, holes = holes, []
        if not outers:
            return None
        polygons = []
        used = set()
        for outer in outers:
            shell = Polygon(outer)
            if not shell.is_valid:
                shell = make_valid(shell)
            attached = []
            for index, hole in enumerate(holes):
                if index in used:
                    continue
                probe = Point(hole[0])
                if shell.contains(probe) or shell.intersects(probe):
                    attached.append(hole)
                    used.add(index)
            poly = Polygon(outer, attached) if attached else Polygon(outer)
            fixed = poly if poly.is_valid else make_valid(poly)
            polygons.extend(as_polygons(fixed))
        if not polygons:
            return None
        if len(polygons) == 1:
            return polygons[0]
        return MultiPolygon(polygons)
    return None


def query_envelopes(url: str, envelopes: list[dict], out_fields: str, where: str = "1=1", offset_tol: float | None = None) -> list[dict]:
    features = []
    seen = set()
    for index, envelope in enumerate(envelopes, start=1):
        offset = 0
        page_guard = set()
        while offset < 200000:
            params = {
                "f": "json",
                "where": where,
                "geometry": json.dumps(envelope),
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "outSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": out_fields,
                "returnGeometry": "true",
                "resultOffset": str(offset),
                "resultRecordCount": "2000",
                "geometryPrecision": "6",
            }
            if offset_tol is not None:
                params["maxAllowableOffset"] = str(offset_tol)
            payload = post_json(url, params)
            batch = payload.get("features") or []
            if not batch:
                break
            identity = json.dumps(batch[0].get("attributes", {}), sort_keys=True)[:180]
            if identity in page_guard:
                break
            page_guard.add(identity)
            fresh = 0
            for feature in batch:
                attrs = feature.get("attributes") or {}
                key = tuple(sorted((str(k), str(v)) for k, v in attrs.items()))
                if key in seen:
                    continue
                seen.add(key)
                features.append(feature)
                fresh += 1
            # Some city servers cap a page at 1,000 and omit exceededTransferLimit.
            # A short page is the end. A full page, or an explicit overflow flag, continues.
            if len(batch) < 1000 and not payload.get("exceededTransferLimit"):
                break
            offset += len(batch)
        log(f"    chunk {index}/{len(envelopes)} cumulative {len(features)}")
    return features


def envelopes_along(route_p) -> list[dict]:
    boxes = []
    for part in line_parts(route_p):
        distance = 0.0
        length = part.length
        if length == 0:
            continue
        while distance < length:
            segment = substring_safe(part, distance, min(distance + CHUNK_M, length))
            distance += CHUNK_M
            padded = segment.buffer(BUFFER_M + 80)
            west, south, east, north = project(padded, TO_WGS).bounds
            boxes.append(
                {
                    "xmin": west - 0.01,
                    "ymin": south - 0.01,
                    "xmax": east + 0.01,
                    "ymax": north + 0.01,
                    "spatialReference": {"wkid": 4326},
                }
            )
    return boxes


def substring_safe(line: LineString, start: float, end: float) -> LineString:
    from shapely.ops import substring

    piece = substring(line, start, end)
    if piece.is_empty or piece.geom_type != "LineString":
        return LineString([line.interpolate(start), line.interpolate(end)])
    return piece


class Measurer:
    def __init__(self, route_p):
        self.parts = line_parts(route_p)
        self.offsets = []
        total = 0.0
        for part in self.parts:
            self.offsets.append(total)
            total += part.length
        self.total = total
        self.route = route_p

    def miles(self, meters: float) -> float:
        return round(meters / MILE_M, 2)

    def locate(self, point: Point) -> float:
        best = None
        for offset, part in zip(self.offsets, self.parts):
            distance = part.distance(point)
            station = offset + part.project(point)
            if best is None or distance < best[0]:
                best = (distance, station)
        return 0.0 if best is None else best[1]

    def overlap(self, geom_p):
        if geom_p is None or geom_p.is_empty:
            return 0.0, []
        inter = self.route.intersection(geom_p)
        if inter.is_empty:
            return 0.0, []
        runs = []
        for line in line_parts(inter):
            start = self.locate(Point(line.coords[0]))
            end = self.locate(Point(line.coords[-1]))
            lo, hi = sorted((start, end))
            runs.append((lo, hi, line.length))
        # Point touches carry no length.
        if not runs and not inter.is_empty:
            return 0.0, []
        runs.sort()
        merged = []
        for lo, hi, length in runs:
            if merged and lo <= merged[-1][1] + 30:
                prev_lo, prev_hi, prev_len = merged[-1]
                merged[-1] = (prev_lo, max(prev_hi, hi), prev_len + length)
            else:
                merged.append((lo, hi, length))
        total = sum(length for _, _, length in merged)
        return total, merged


def feature_geom(feature: dict):
    geom = esri_to_geom(feature.get("geometry"))
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    return geom


def to_display(geom_p, tolerance: float):
    if geom_p is None or geom_p.is_empty:
        return None
    simplified = geom_p.simplify(tolerance, preserve_topology=True)
    if simplified.is_empty:
        simplified = geom_p
    return mapping(project(simplified, TO_WGS))


def bbox_of(geom_p):
    if geom_p is None or geom_p.is_empty:
        return None
    west, south, east, north = project(geom_p, TO_WGS).bounds
    return [round(west, 5), round(south, 5), round(east, 5), round(north, 5)]


def dump(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def fc(features: list) -> dict:
    return {"type": "FeatureCollection", "features": features}


def clean_label(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text in {"", "_", "UNNAMED", "N;A", "None"}:
        return ""
    if len(text) > 2 and text[1] == ";" and text[0] in "NSEW":
        text = text[2:].strip()
    return text


def road_name(prefix: str, label: str, rte_nm: str) -> str:
    if prefix in {"IH", "US", "UA", "UP", "SH", "SL", "SS", "BI", "BU", "BS", "BF", "FM", "RM", "RR", "FS", "RS", "PR", "RE", "TL"}:
        if label and (label.replace(" ", "").replace("-", "").isdigit() or len(label) <= 8):
            return f"{prefix} {label}".strip()
    if label:
        return label
    return rte_nm or prefix or "Unnamed road"


def crossing_count(route_p, line_p) -> tuple[int, float]:
    inter = route_p.intersection(line_p)
    crossings = 0
    parallel = 0.0

    def walk(geom):
        nonlocal crossings, parallel
        if geom.is_empty:
            return
        kind = geom.geom_type
        if kind == "Point":
            crossings += 1
        elif kind == "MultiPoint":
            crossings += len(geom.geoms)
        elif kind in {"LineString", "LinearRing"}:
            if geom.length < 40:
                crossings += 1
            else:
                parallel += geom.length
        elif kind == "GeometryCollection":
            for child in geom.geoms:
                walk(child)
        elif kind.startswith("Multi"):
            for child in geom.geoms:
                walk(child)

    walk(inter)
    return crossings, parallel


def safe_union(geoms):
    cleaned = []
    for geom in geoms:
        if geom is None or geom.is_empty:
            continue
        piece = geom if geom.is_valid else make_valid(geom)
        if piece is not None and not piece.is_empty:
            cleaned.append(piece)
    if not cleaned:
        return None
    try:
        merged = union_all(cleaned)
    except Exception:
        merged = cleaned[0]
        for piece in cleaned[1:]:
            try:
                merged = merged.union(piece)
            except Exception:
                continue
    if merged is not None and not merged.is_valid:
        merged = make_valid(merged)
    return merged


def screen_polygons(name, url, fields, envelopes, buffer_p, measurer, name_of, extra_of=None, where="1=1"):
    log(f"  querying {name}")
    raw = query_envelopes(url, envelopes, fields, where=where, offset_tol=0.0002)
    groups: dict[str, dict] = {}
    for feature in raw:
        geom = feature_geom(feature)
        if geom is None:
            continue
        try:
            geom_p = project(geom, TO_TX)
        except Exception:
            continue
        if not geom_p.intersects(buffer_p):
            continue
        attrs = feature.get("attributes") or {}
        key, label, detail = name_of(attrs)
        if key is None:
            continue
        bucket = groups.setdefault(
            key,
            {"name": label, "detail": detail, "geoms": [], "extra": extra_of(attrs) if extra_of else {}},
        )
        bucket["geoms"].append(geom_p)
    rows = []
    map_features = []
    kept_geoms = []
    for key, bucket in groups.items():
        merged = safe_union(bucket["geoms"])
        if merged is None or merged.is_empty:
            continue
        try:
            clip = merged.intersection(buffer_p)
        except Exception:
            clip = make_valid(merged).intersection(buffer_p)
        if clip is None or clip.is_empty:
            continue
        try:
            meters, runs = measurer.overlap(merged)
        except Exception as exc:
            log(f"    skip {bucket['name']}: {exc}")
            continue
        acres = clip.area / ACRE_M2
        if meters < 8 and acres < 1:
            continue
        run_text = ", ".join(
            f"{measurer.miles(lo)}–{measurer.miles(hi)}" for lo, hi, _ in runs
        )
        row = {
            "id": str(key),
            "name": bucket["name"],
            "detail": bucket["detail"],
            "routeMiles": measurer.miles(meters),
            "routeMeters": meters,
            "stationRuns": [{"fromM": lo, "toM": hi, "meters": length} for lo, hi, length in runs],
            "bufferAcres": round(acres, 1),
            "fromMile": measurer.miles(runs[0][0]) if runs else None,
            "toMile": measurer.miles(runs[-1][1]) if runs else None,
            "stations": run_text,
            "bbox": bbox_of(clip),
            **bucket["extra"],
        }
        rows.append(row)
        kept_geoms.append((row["name"], merged))
        display = to_display(clip, 18)
        if display:
            map_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "name": row["name"],
                        "detail": row["detail"],
                        "routeMiles": row["routeMiles"],
                        "stations": run_text,
                        **bucket["extra"],
                    },
                    "geometry": display,
                }
            )
    rows.sort(key=lambda row: (row["fromMile"] is None, row["fromMile"] or 0, -row["routeMiles"]))
    return rows, map_features, kept_geoms


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    source = find_kmz(args[0] if args else None)
    out_dir = Path(args[1]) if len(args) > 1 else ROOT / "public" / "data"
    log(f"Route file: {source}")
    title, route, markers, segments = load_route_file(source)
    route_p = project(route, TO_TX)
    if route_p.length < 1:
        raise SystemExit("Route length is zero.")
    buffer_p = route_p.buffer(BUFFER_M, cap_style=1, join_style=1)
    measurer = Measurer(route_p)
    route_miles = measurer.miles(route_p.length)
    log(f"Route {route_miles} mi, buffer {BUFFER_FEET} ft each side ({BUFFER_M:.1f} m)")
    boxes = envelopes_along(route_p)
    log(f"Query tiles: {len(boxes)}")

    notes = [
        f"Buffer is {BUFFER_FEET:,} feet ({BUFFER_M:.1f} m) on each side of the drawn line, measured in NAD83 / Texas Centric Albers Equal Area (EPSG:3083).",
        "Distances are plan lengths, not field-measured slope distances.",
        "Call 811 before any excavation. City water, sewer, storm, and gas mains are included only where that city publishes them. Service laterals, private lines, and distribution electric (CenterPoint, AEP, CPS Energy) are not in this screen.",
        "City streets are left out of the road query so the long corridor stays on state routes and county roads.",
        "Pipeline and transmission lines are published centerlines. Treat a hit as a conflict to verify, not as a located utility.",
        "Surface-management miles cover mapped public land only. Mileage with no surface manager is private or unmapped, not a clearance.",
        "Station ranges are miles along the drawn path from its start. A range can skip gaps where the route leaves and re-enters.",
    ]
    layer_errors = []

    def guard(label, fn, width):
        try:
            return fn()
        except Exception as exc:
            log(f"  FAILED {label}: {exc}")
            traceback.print_exc()
            layer_errors.append({"layer": label, "message": str(exc)})
            return tuple([] for _ in range(width))

    counties, county_features, county_geoms = guard(
        "Counties",
        lambda: screen_polygons(
            "counties",
            f"{TIGER}/State_County/MapServer/1/query",
            "GEOID,STATE,NAME,BASENAME",
            boxes,
            buffer_p,
            measurer,
            lambda a: (
                a.get("GEOID") or a.get("NAME"),
                a.get("NAME") or "County",
                STATE_FIPS.get(str(a.get("STATE") or ""), f"State FIPS {a.get('STATE')}"),
            ),
            lambda a: {"level": "county", "state": STATE_FIPS.get(str(a.get("STATE") or ""), str(a.get("STATE") or ""))},
        ),
        3,
    )
    cities, city_features, _city_geoms = guard(
        "Cities",
        lambda: screen_polygons(
            "cities",
            f"{TIGER}/Places_CouSub_ConCity_SubMCD/MapServer/4/query",
            "GEOID,NAME,BASENAME,LSADC,STATE",
            boxes,
            buffer_p,
            measurer,
            lambda a: (a.get("GEOID") or a.get("NAME"), a.get("NAME") or "City", "Incorporated place"),
            lambda a: {"level": "city"},
        ),
        3,
    )

    def land_name(attrs):
        code = (attrs.get("ADMIN_AGENCY_CODE") or "").strip()
        if code in SKIP_AGENCIES:
            return None, None, None
        label, level = AGENCIES.get(code, (code or "Unlisted agency", "federal"))
        unit = clean_label(attrs.get("ADMIN_UNIT_NAME"))
        key = f"{code}|{unit or label}"
        detail = unit or {"federal": "Federal surface", "tribal": "Tribal surface", "state": "State surface", "local": "Local surface"}.get(level, "Surface")
        return key, (f"{label} — {unit}" if unit else label), detail

    land, land_features, _land_geoms = guard(
        "Surface management",
        lambda: screen_polygons(
            "surface management",
            BLM,
            "ADMIN_AGENCY_CODE,ADMIN_UNIT_NAME,ADMIN_DEPT_CODE,ADMIN_ST",
            boxes,
            buffer_p,
            measurer,
            land_name,
            lambda a: {
                "agency": (a.get("ADMIN_AGENCY_CODE") or "").strip(),
                "level": AGENCIES.get((a.get("ADMIN_AGENCY_CODE") or "").strip(), ("", "federal"))[1],
            },
        ),
        3,
    )

    log("  querying roads")
    road_rows, road_layers = guard(
        "Roads",
        lambda: screen_roads(boxes, buffer_p, route_p, county_geoms),
        2,
    )
    log("  querying utilities")
    try:
        utility_rows, utility_layers, utility_errors = screen_utilities(boxes, buffer_p, route_p)
        layer_errors.extend(utility_errors)
    except Exception as exc:
        log(f"  FAILED Utilities: {exc}")
        traceback.print_exc()
        layer_errors.append({"layer": "Utilities", "message": str(exc)})
        utility_rows, utility_layers = [], {}

    city_meters = 0.0
    city_parts = [geom for _name, geom in _city_geoms if geom is not None and not geom.is_empty]
    if city_parts:
        city_meters = measurer.overlap(union_all(city_parts))[0]
    state_land = sum(row["routeMiles"] for row in land if row.get("level") == "state")
    local_land = sum(row["routeMiles"] for row in land if row.get("level") == "local")
    federal_names = []
    for row in land:
        if row.get("level") in {"federal", "tribal"} and row["name"] not in federal_names:
            federal_names.append(row["name"].split(" — ")[0])

    def crossings(group: str) -> int:
        if not isinstance(road_rows, list):
            return 0
        return int(sum(row["crossings"] for row in road_rows if row["group"] == group))

    states = []
    for row in counties:
        state = row.get("state")
        if state and state not in states:
            states.append(state)

    west, south, east, north = project(buffer_p, TO_WGS).bounds
    report = {
        "title": route_title(title, source),
        "sourceFile": source.name,
        "bufferFeet": BUFFER_FEET,
        "crs": "EPSG:3083 NAD83 / Texas Centric Albers Equal Area",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "routeMiles": route_miles,
        "states": states,
        "bounds": [round(west, 5), round(south, 5), round(east, 5), round(north, 5)],
        "summary": {
            "counties": len(counties),
            "cities": len(cities),
            "unincorporatedMiles": measurer.miles(max(route_p.length - city_meters, 0)),
            "federalAgencies": federal_names,
            "stateLandMiles": round(state_land, 2),
            "localLandMiles": round(local_land, 2),
            "stateRoadCrossings": crossings("state"),
            "countyRoadCrossings": crossings("county"),
            "cityStreetCrossings": crossings("city"),
            "utilityCrossings": int(
                sum(row["crossings"] for row in utility_rows if not str(row.get("kind", "")).startswith("local-"))
            )
            if isinstance(utility_rows, list)
            else 0,
            "localUtilityCrossings": int(
                sum(row["crossings"] for row in utility_rows if str(row.get("kind", "")).startswith("local-"))
            )
            if isinstance(utility_rows, list)
            else 0,
        },
        "segments": segments,
        "counties": counties,
        "cities": cities,
        "land": land,
        "roads": road_rows if isinstance(road_rows, list) else [],
        "utilities": utility_rows if isinstance(utility_rows, list) else [],
        "markers": markers,
        "sources": [
            {"name": "Route", "detail": f"{source.name}, buffered {BUFFER_FEET:,} ft each side."},
            {"name": "Counties and cities", "detail": "US Census Bureau TIGERweb, January 1, 2026 counties and incorporated places."},
            {"name": "Federal, state, and local land", "detail": "BLM National Surface Management Agency, excluding private and undefined. Bureau of Reclamation is coded USBR."},
            {"name": "Roads", "detail": "TxDOT roadway inventory, limited to the state system (IH, US, SH, FM, RM, loops, spurs, park, recreational, business, toll) and county roads (CR). City streets are not queried."},
            {"name": "Electric transmission", "detail": "HIFLD electric power transmission lines."},
            {"name": "Pipelines", "detail": "EIA natural gas, hydrocarbon gas liquids, petroleum product, and crude oil pipelines."},
            {"name": "Rail", "detail": "USDOT North American Rail Network lines."},
            {
                "name": "City and county utilities",
                "detail": (
                    "Published mains only. Houston Public Works water, wastewater gravity mains, and storm gravity mains. "
                    "SAWS water mains in San Antonio. Corpus Christi water, wastewater, storm, and gas. "
                    "Victoria water, sanitary sewer, and storm. Rosenberg water, sewer gravity mains, and storm lines. "
                    "El Campo water mains. Bee County water mains. Rockport water lines. "
                    "Harris County publishes storm gravity mains and drainage channels, but that layer covers a small area in northern Harris County and does not meet this corridor. "
                    "CPS Energy electric and gas distribution require a login and are not included. "
                    "No public pipe inventory was found for the other incorporated places this corridor crosses, including Floresville, Kenedy, Portland, Aransas Pass, Refugio, Wharton, Edna, and Sugar Land. Rockport's published water file only covers a short piece of the corridor."
                ),
            },
        ],
        "notes": notes,
        "layerErrors": layer_errors,
    }

    route_display = to_display(route_p, 4)
    buffer_display = to_display(buffer_p, 25)
    route_feature = {
        "type": "Feature",
        "properties": {"name": report["title"], "miles": route_miles},
        "geometry": route_display,
    }
    buffer_feature = {
        "type": "Feature",
        "properties": {"feet": BUFFER_FEET},
        "geometry": buffer_display,
    }
    marker_features = [
        {
            "type": "Feature",
            "properties": {"name": marker["name"]},
            "geometry": {"type": "Point", "coordinates": [marker["lon"], marker["lat"]]},
        }
        for marker in markers
    ]

    dump(out_dir / "report.json", report)
    dump(out_dir / "route.geojson", fc([route_feature]))
    dump(out_dir / "buffer.geojson", fc([buffer_feature]))
    dump(out_dir / "counties.geojson", fc(county_features))
    dump(out_dir / "cities.geojson", fc(city_features))
    dump(out_dir / "land.geojson", fc(land_features))
    dump(out_dir / "markers.geojson", fc(marker_features))
    if isinstance(road_layers, dict):
        for key, features in road_layers.items():
            dump(out_dir / f"roads-{key}.geojson", fc(features))
    if isinstance(utility_layers, dict):
        for key, features in utility_layers.items():
            dump(out_dir / f"util-{key}.geojson", fc(features))
    log(f"Wrote {out_dir}")
    log(
        f"Counties {len(counties)}, cities {len(cities)}, land {len(land)}, "
        f"roads {len(report['roads'])}, utilities {len(report['utilities'])}, errors {len(layer_errors)}"
    )


def screen_roads(boxes, buffer_p, route_p, counties):
    prepared = []
    for name, geom in counties or []:
        if geom is None or geom.is_empty:
            continue
        prepared.append((name, prep(geom)))
    raw = query_envelopes(
        TXDOT,
        boxes,
        "RTE_NM,RTE_PRFX,MAP_LBL,RDBD_TYPE,COUNTY,GID",
        where=(
            "RTE_PRFX IN ('IH','US','UA','UP','SH','SL','SS','BI','BU','BS','BF',"
            "'FM','RM','RR','FS','RS','PR','RE','TL','CR','FD','PA')"
        ),
        offset_tol=0.00005,
    )
    grouped: dict[tuple, dict] = {}
    map_features = {"state": [], "county": [], "city": [], "other": []}
    for feature in raw:
        geom = feature_geom(feature)
        if geom is None or geom.geom_type not in {"LineString", "MultiLineString"}:
            continue
        geom_p = project(geom, TO_TX)
        if not geom_p.intersects(buffer_p):
            continue
        clip = geom_p.intersection(buffer_p)
        parts = line_parts(clip)
        if not parts:
            continue
        clip_line = parts[0] if len(parts) == 1 else MultiLineString(parts)
        miles = clip_line.length / MILE_M
        crossings, _parallel = crossing_count(route_p, geom_p)
        if miles < 0.01 and crossings == 0:
            continue
        attrs = feature.get("attributes") or {}
        prefix = (attrs.get("RTE_PRFX") or "").strip() or "?"
        group, class_name = ROAD_CLASS.get(prefix, ("other", "Other road"))
        label = clean_label(attrs.get("MAP_LBL"))
        rte_nm = clean_label(attrs.get("RTE_NM"))
        name = road_name(prefix, label, rte_nm)
        county = clean_label(attrs.get("COUNTY"))
        if not county and prepared:
            point = clip_line.interpolate(0.5, normalized=True)
            for county_name, prepared_geom in prepared:
                if prepared_geom.intersects(point):
                    county = county_name
                    break
        key = (group, prefix, name)
        bucket = grouped.setdefault(
            key,
            {
                "name": name,
                "group": group,
                "prefix": prefix,
                "className": class_name,
                "counties": set(),
                "crossings": 0,
                "meters": 0.0,
                "geoms": [],
            },
        )
        if county and county != "_":
            bucket["counties"].add(county.title() if county.isupper() else county)
        bucket["crossings"] += crossings
        bucket["meters"] += clip_line.length
        bucket["geoms"].append(clip_line)
        display = to_display(clip_line, 10)
        if display:
            map_features[group].append(
                {
                    "type": "Feature",
                    "properties": {"name": name, "detail": class_name, "group": group},
                    "geometry": display,
                }
            )
    rows = []
    for bucket in grouped.values():
        merged = union_all(bucket["geoms"])
        rows.append(
            {
                "id": f"{bucket['group']}|{bucket['prefix']}|{bucket['name']}",
                "name": bucket["name"],
                "group": bucket["group"],
                "prefix": bucket["prefix"],
                "className": bucket["className"],
                "counties": ", ".join(sorted(bucket["counties"])) or "—",
                "crossings": bucket["crossings"],
                "bufferMiles": round(bucket["meters"] / MILE_M, 2),
                "bbox": bbox_of(merged),
            }
        )
    rows.sort(key=lambda row: (-row["crossings"], -row["bufferMiles"], row["name"]))
    return rows, map_features


UTILITY_SPECS = [
    {
        "kind": "transmission",
        "label": "Electric transmission",
        "url": TRANSMISSION,
        "fields": "OWNER,VOLTAGE,VOLT_CLASS,TYPE,STATUS,SUB_1,SUB_2,OBJECTID",
        "name": lambda a: clean_label(a.get("OWNER")) or "Unknown owner",
        "detail": lambda a: " · ".join(
            bit
            for bit in [
                f"{a.get('VOLTAGE')} kV" if a.get("VOLTAGE") not in (None, "", -999999) else clean_label(a.get("VOLT_CLASS")),
                clean_label(a.get("TYPE")),
                clean_label(a.get("STATUS")),
            ]
            if bit
        ),
    },
    {
        "kind": "gas",
        "label": "Natural gas pipeline",
        "url": f"{EIA}/Natural_Gas_Interstate_and_Intrastate_Pipelines_1/FeatureServer/0/query",
        "fields": "Operator,TYPEPIPE,Status,FID",
        "name": lambda a: clean_label(a.get("Operator")) or "Unknown operator",
        "detail": lambda a: " · ".join(bit for bit in [clean_label(a.get("TYPEPIPE")), clean_label(a.get("Status"))] if bit) or "Natural gas",
    },
    {
        "kind": "hgl",
        "label": "Hydrocarbon gas liquids",
        "url": f"{EIA}/Hydrocarbon_Gas_Liquids_Pipelines_1/FeatureServer/0/query",
        "fields": "Opername,Pipename,FID",
        "name": lambda a: clean_label(a.get("Opername")) or "Unknown operator",
        "detail": lambda a: clean_label(a.get("Pipename")) or "Hydrocarbon gas liquids",
    },
    {
        "kind": "products",
        "label": "Petroleum products",
        "url": f"{EIA}/Petroleum_Products_Pipelines_1/FeatureServer/0/query",
        "fields": "Opername,Pipename,FID",
        "name": lambda a: clean_label(a.get("Opername")) or "Unknown operator",
        "detail": lambda a: clean_label(a.get("Pipename")) or "Petroleum products",
    },
    {
        "kind": "crude",
        "label": "Crude oil pipeline",
        "url": CRUDE,
        "fields": "opername,pipename,objectid",
        "name": lambda a: clean_label(a.get("opername")) or "Unknown operator",
        "detail": lambda a: clean_label(a.get("pipename")) or "Crude oil",
    },
    {
        "kind": "rail",
        "label": "Railroad",
        "url": RAIL,
        "fields": "RROWNER1,SUBDIV,TRACKS,PASSNGR,STATEAB,OBJECTID",
        "name": lambda a: clean_label(a.get("RROWNER1")) or "Unknown railroad",
        "detail": lambda a: " · ".join(
            bit
            for bit in [
                clean_label(a.get("SUBDIV")),
                f"{a.get('TRACKS')} tracks" if a.get("TRACKS") else "",
                "Passenger" if str(a.get("PASSNGR") or "") in {"1", "Y", "Yes"} else "",
            ]
            if bit
        )
        or "Rail line",
    },
]


def _fixed(value: str):
    return lambda _attrs: value


# City pipe inventories. Each bbox is west, south, east, north in WGS84 and limits
# which route tiles are sent to that city. Counts are mains inside the corridor,
# not the whole city network.
LOCAL_SPECS = [
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "Houston",
        "url": "https://services.arcgis.com/NummVBqZSIJKUeVR/arcgis/rest/services/Houston_Water_Main/FeatureServer/0/query",
        "fields": "OBJECTID",
        "name": _fixed("Houston Public Works"),
        "detail": _fixed("Water mains"),
        "bbox": [-95.85, 29.45, -95.05, 30.05],
    },
    {
        "kind": "local-sewer",
        "label": "City sewer",
        "level": "city",
        "jurisdiction": "Houston",
        "url": "https://geohwp.houstontx.gov/arcgis/rest/services/01_BaseData_Infrastructure/Sewer_Network/FeatureServer/11/query",
        "fields": "OBJECTID",
        "name": _fixed("Houston Public Works"),
        "detail": _fixed("Wastewater gravity mains"),
        "bbox": [-95.85, 29.45, -95.05, 30.05],
    },
    {
        "kind": "local-storm",
        "label": "City storm",
        "level": "city",
        "jurisdiction": "Houston",
        "url": "https://geogimstest.houstontx.gov/arcgis/rest/services/HW/Stormdrain/MapServer/12/query",
        "fields": "OBJECTID",
        "name": _fixed("Houston Public Works"),
        "detail": _fixed("Storm gravity mains"),
        "bbox": [-95.85, 29.45, -95.05, 30.05],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "San Antonio",
        "url": "https://maps.pape-dawson.com/server2/rest/services/PD_GIS_Webmap/PD_GIS_WebMap__SanAntonio_External/MapServer/87/query",
        "fields": "OBJECTID",
        "name": _fixed("San Antonio Water System"),
        "detail": _fixed("Water mains"),
        "bbox": [-98.75, 29.15, -98.20, 29.70],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "Corpus Christi",
        "url": "https://services.arcgis.com/0J4ZNc4NaTguvRy0/ArcGIS/rest/services/OpenData/FeatureServer/27/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Corpus Christi"),
        "detail": _fixed("Water mains"),
        "bbox": [-97.75, 27.50, -97.10, 27.95],
    },
    {
        "kind": "local-sewer",
        "label": "City sewer",
        "level": "city",
        "jurisdiction": "Corpus Christi",
        "url": "https://services.arcgis.com/0J4ZNc4NaTguvRy0/ArcGIS/rest/services/OpenData/FeatureServer/32/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Corpus Christi"),
        "detail": _fixed("Wastewater mains"),
        "bbox": [-97.75, 27.50, -97.10, 27.95],
    },
    {
        "kind": "local-storm",
        "label": "City storm",
        "level": "city",
        "jurisdiction": "Corpus Christi",
        "url": "https://services.arcgis.com/0J4ZNc4NaTguvRy0/ArcGIS/rest/services/OpenData/FeatureServer/22/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Corpus Christi"),
        "detail": _fixed("Storm pipes"),
        "bbox": [-97.75, 27.50, -97.10, 27.95],
    },
    {
        "kind": "local-gas",
        "label": "City gas",
        "level": "city",
        "jurisdiction": "Corpus Christi",
        "url": "https://services.arcgis.com/0J4ZNc4NaTguvRy0/ArcGIS/rest/services/OpenData/FeatureServer/26/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Corpus Christi"),
        "detail": _fixed("Gas mains"),
        "bbox": [-97.75, 27.50, -97.10, 27.95],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "Victoria",
        "url": "https://services6.arcgis.com/z8Duli34FfmN3nn5/arcgis/rest/services/City_of_Victoria_Water_Distribution_Mains/FeatureServer/0/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Victoria"),
        "detail": _fixed("Water mains"),
        "bbox": [-97.20, 28.65, -96.80, 29.00],
    },
    {
        "kind": "local-sewer",
        "label": "City sewer",
        "level": "city",
        "jurisdiction": "Victoria",
        "url": "https://services6.arcgis.com/z8Duli34FfmN3nn5/arcgis/rest/services/City_of_Victoria_Sanitary_Sewer_Mains/FeatureServer/0/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Victoria"),
        "detail": _fixed("Sanitary sewer mains"),
        "bbox": [-97.20, 28.65, -96.80, 29.00],
    },
    {
        "kind": "local-storm",
        "label": "City storm",
        "level": "city",
        "jurisdiction": "Victoria",
        "url": "https://services6.arcgis.com/z8Duli34FfmN3nn5/arcgis/rest/services/City_of_Victoria_Storm_Sewer_Main/FeatureServer/0/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Victoria"),
        "detail": _fixed("Storm mains"),
        "bbox": [-97.20, 28.65, -96.80, 29.00],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "Rosenberg",
        "url": "https://maps.rosenbergtx.gov/server/rest/services/TylerTech/TT_Munis/MapServer/80/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Rosenberg"),
        "detail": _fixed("Water mains"),
        "bbox": [-96.00, 29.45, -95.65, 29.70],
    },
    {
        "kind": "local-sewer",
        "label": "City sewer",
        "level": "city",
        "jurisdiction": "Rosenberg",
        "url": "https://maps.rosenbergtx.gov/server/rest/services/TylerTech/TT_Munis/MapServer/72/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Rosenberg"),
        "detail": _fixed("Sewer gravity mains"),
        "bbox": [-96.00, 29.45, -95.65, 29.70],
    },
    {
        "kind": "local-storm",
        "label": "City storm",
        "level": "city",
        "jurisdiction": "Rosenberg",
        "url": "https://maps.rosenbergtx.gov/server/rest/services/TylerTech/TT_Munis/MapServer/7/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Rosenberg"),
        "detail": _fixed("Storm lines"),
        "bbox": [-96.00, 29.45, -95.65, 29.70],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "El Campo",
        "url": "https://services2.arcgis.com/HNMIfnmUIg26wHJa/arcgis/rest/services/City_of_El_Campo_Water_Network_WFL1/FeatureServer/18/query",
        "fields": "objectid",
        "name": _fixed("City of El Campo"),
        "detail": _fixed("Water mains"),
        "bbox": [-96.50, 29.05, -96.05, 29.40],
    },
    {
        "kind": "local-county-water",
        "label": "County water",
        "level": "county",
        "jurisdiction": "Bee County",
        "url": "https://services1.arcgis.com/BSnEnFfEn54YLVeq/arcgis/rest/services/Main_Water_Lines_in_Bee_County/FeatureServer/33/query",
        "fields": "FID",
        "name": _fixed("Bee County"),
        "detail": _fixed("Water mains"),
        "bbox": [-98.00, 28.25, -97.55, 28.55],
    },
    {
        "kind": "local-water",
        "label": "City water",
        "level": "city",
        "jurisdiction": "Rockport",
        "url": "https://services.arcgis.com/QiFO0pStAs0GCOKW/arcgis/rest/services/Rockport_Water_lines_20260530/FeatureServer/0/query",
        "fields": "OBJECTID",
        "name": _fixed("City of Rockport"),
        "detail": _fixed("Water lines"),
        "bbox": [-97.20, 27.95, -96.95, 28.20],
    },
    {
        "kind": "local-county-storm",
        "label": "County storm",
        "level": "county",
        "jurisdiction": "Harris County",
        "url": "https://services2.arcgis.com/Q162lMMZLeb8KwDU/arcgis/rest/services/Storm_Utilities_(Public_View)/FeatureServer/7/query",
        "fields": "OBJECTID",
        "name": _fixed("Harris County Flood Control"),
        "detail": _fixed("Storm gravity mains"),
        "bbox": [-96.05, 29.40, -95.00, 30.10],
    },
    {
        "kind": "local-county-storm",
        "label": "County storm",
        "level": "county",
        "jurisdiction": "Harris County",
        "url": "https://services2.arcgis.com/Q162lMMZLeb8KwDU/arcgis/rest/services/Storm_Utilities_(Public_View)/FeatureServer/8/query",
        "fields": "OBJECTID",
        "name": _fixed("Harris County Flood Control"),
        "detail": _fixed("Drainage channels"),
        "bbox": [-96.05, 29.40, -95.00, 30.10],
    },
]


def boxes_touching(boxes, limit):
    if not limit:
        return boxes
    west, south, east, north = limit
    return [
        box
        for box in boxes
        if not (box["xmax"] < west or box["xmin"] > east or box["ymax"] < south or box["ymin"] > north)
    ]


def screen_utilities(boxes, buffer_p, route_p, specs=None):
    rows = []
    errors = []
    specs = list(specs) if specs is not None else UTILITY_SPECS + LOCAL_SPECS
    layers = {spec["kind"]: [] for spec in specs}
    buffer_prep = prep(buffer_p)
    for spec in specs:
        use = boxes_touching(boxes, spec.get("bbox"))
        log(f"    {spec['label']}" + (f" ({spec.get('jurisdiction')}, {len(use)} tiles)" if spec.get("jurisdiction") else ""))
        if spec.get("bbox") and not use:
            continue
        raw = None
        last_error: Exception | None = None
        for offset_tol in (spec.get("offset", 0.00008), None):
            try:
                raw = query_envelopes(spec["url"], use, spec["fields"], offset_tol=offset_tol)
                break
            except Exception as exc:
                last_error = exc
                if offset_tol is None:
                    break
                log(f"    retry {spec['label']} without generalization")
        if raw is None:
            log(f"    FAILED {spec['label']}: {last_error}")
            errors.append({"layer": f"{spec['label']} — {spec.get('jurisdiction') or spec['kind']}", "message": str(last_error)})
            continue
        grouped: dict[tuple, dict] = {}
        kept = 0
        for index, feature in enumerate(raw, start=1):
            if index % 20000 == 0:
                log(f"      screened {index}/{len(raw)}")
            geom = feature_geom(feature)
            if geom is None:
                continue
            geom_p = project(geom, TO_TX)
            if geom_p.geom_type not in {"LineString", "MultiLineString"}:
                continue
            if not buffer_prep.intersects(geom_p):
                continue
            kept += 1
            clip = geom_p.intersection(buffer_p)
            parts = line_parts(clip)
            if not parts:
                continue
            clip_line = parts[0] if len(parts) == 1 else MultiLineString(parts)
            crossings, _parallel = crossing_count(route_p, geom_p)
            miles = clip_line.length / MILE_M
            if miles < 0.01 and crossings == 0:
                continue
            attrs = feature.get("attributes") or {}
            name = spec["name"](attrs)
            detail = spec["detail"](attrs)
            jurisdiction = spec.get("jurisdiction") or ""
            key = (name, detail, jurisdiction)
            bucket = grouped.setdefault(
                key,
                {
                    "name": name,
                    "detail": detail,
                    "jurisdiction": jurisdiction,
                    "level": spec.get("level") or "national",
                    "crossings": 0,
                    "meters": 0.0,
                    "geoms": [],
                },
            )
            bucket["crossings"] += crossings
            bucket["meters"] += clip_line.length
            bucket["geoms"].append(clip_line)
            display = to_display(clip_line, 12)
            if display:
                layers[spec["kind"]].append(
                    {
                        "type": "Feature",
                        "properties": {
                            "name": name,
                            "detail": detail,
                            "kind": spec["kind"],
                            "kindLabel": spec["label"],
                            "jurisdiction": jurisdiction,
                        },
                        "geometry": display,
                    }
                )
        log(f"      {kept} inside the buffer")
        for bucket in grouped.values():
            merged = union_all(bucket["geoms"])
            rows.append(
                {
                    "id": f"{spec['kind']}|{bucket['jurisdiction']}|{bucket['name']}|{bucket['detail']}",
                    "kind": spec["kind"],
                    "kindLabel": spec["label"],
                    "name": bucket["name"],
                    "detail": bucket["detail"],
                    "jurisdiction": bucket["jurisdiction"],
                    "level": bucket["level"],
                    "crossings": bucket["crossings"],
                    "bufferMiles": round(bucket["meters"] / MILE_M, 2),
                    "bbox": bbox_of(merged),
                }
            )
    rows.sort(key=lambda row: (-row["crossings"], -row["bufferMiles"], row["kind"], row["name"]))
    return rows, layers, errors


if __name__ == "__main__":
    main()
