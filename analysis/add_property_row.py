"""Add property lines and TxDOT right-of-way lines to the corridor KMZ.

Property lines are the edges of Texas appraisal parcels that fall inside the
2,000-foot buffer. Right-of-way lines are TxDOT's 2020 on-system ROW linework,
clipped to the same buffer. County and city street ROW that is not in that
TxDOT layer is not drawn.
"""

from __future__ import annotations

import json
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_corridor as b
from export_kmz import geometry_kml
from shapely.geometry import box
from shapely.prepared import prep

socket.setdefaulttimeout(50)

PARCELS = "https://services2.arcgis.com/iDGPUUUgFO4fjN9P/arcgis/rest/services/Texas_Land_Parcels/FeatureServer/0/query"
ROW = "https://services.arcgis.com/KTcxiTD9dsQw4r7Z/arcgis/rest/services/right_of_way20/FeatureServer/0/query"
KMZ = b.ROOT / "public" / "data" / "att-texas-corridor.kmz"


def clean(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"", "none", "null", "nan"}:
        return ""
    return text


def fetch(url: str, params: dict, timeout: int = 50) -> dict:
    body = urllib.parse.urlencode(params).encode()
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            request = urllib.request.Request(
                url,
                data=body,
                headers={"User-Agent": "texas-path-corridor/1.0", "Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode())
            if payload.get("error"):
                raise RuntimeError(str(payload["error"])[:240])
            return payload
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError, socket.timeout) as exc:
            last_error = exc
            b.log(f"    request failed ({attempt + 1}/2): {exc}")
            time.sleep(1.5)
    raise RuntimeError(str(last_error))


def oriented_ring(coords, clockwise: bool) -> list:
    ring = [[round(x, 6), round(y, 6)] for x, y in coords]
    if len(ring) < 4:
        return []
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    area = b.signed_area(ring)
    is_clockwise = area < 0
    if clockwise != is_clockwise:
        ring = list(reversed(ring))
    return ring


def esri_polygon(shape) -> dict:
    rings = []
    for poly in b.as_polygons(shape):
        outer = oriented_ring(poly.exterior.coords, True)
        if outer:
            rings.append(outer)
        for hole in poly.interiors:
            inner = oriented_ring(hole.coords, False)
            if inner:
                rings.append(inner)
    return {"rings": rings, "spatialReference": {"wkid": 4326}}


def corridor_shapes(route_p):
    """Buffer slices in the same order as the 25-mile route tiles."""
    query_p = route_p.buffer(b.BUFFER_M + 50, cap_style=1, join_style=1)
    query_w = b.project(query_p, b.TO_WGS)
    shapes = []
    for part in b.line_parts(route_p):
        distance = 0.0
        length = part.length
        if length == 0:
            continue
        while distance < length:
            segment = b.substring_safe(part, distance, min(distance + b.CHUNK_M, length))
            distance += b.CHUNK_M
            padded = segment.buffer(b.BUFFER_M + 80)
            west, south, east, north = b.project(padded, b.TO_WGS).bounds
            env = box(west - 0.01, south - 0.01, east + 0.01, north + 0.01)
            shapes.append(query_w.intersection(env))
    return shapes


def page_params(geometry: dict, geometry_type: str, fields: str, offset: int) -> dict:
    return {
        "f": "json",
        "where": "1=1",
        "geometry": json.dumps(geometry),
        "geometryType": geometry_type,
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": fields,
        "returnGeometry": "true",
        "resultOffset": str(offset),
        "resultRecordCount": "2000",
        "geometryPrecision": "6",
        "maxAllowableOffset": "0.00003",
    }


def pages(url: str, geometry: dict, geometry_type: str, fields: str):
    offset = 0
    seen_page = set()
    while offset < 250000:
        payload = fetch(url, page_params(geometry, geometry_type, fields, offset))
        batch = payload.get("features") or []
        b.log(f"    page offset {offset} features {len(batch)}")
        if not batch:
            return
        identity = str((batch[0].get("attributes") or {}).get("OBJECTID") or (batch[0].get("attributes") or {}).get("FID"))
        if identity in seen_page:
            return
        seen_page.add(identity)
        yield from batch
        if len(batch) < 1000 and not payload.get("exceededTransferLimit"):
            return
        offset += len(batch)


def query_shape(url: str, shape, fields: str, depth: int = 0):
    if shape is None or shape.is_empty:
        return
    if depth == 0:
        shape = shape.simplify(0.00015, preserve_topology=True)
    geometry = esri_polygon(shape)
    if not geometry["rings"]:
        return
    try:
        yield from pages(url, geometry, "esriGeometryPolygon", fields)
        return
    except Exception as exc:
        if depth >= 2:
            b.log(f"    tile failed: {exc}")
            return
        b.log(f"    splitting depth {depth}: {exc}")
        west, south, east, north = shape.bounds
        mid_x = (west + east) / 2
        mid_y = (south + north) / 2
        for bounds in (
            (west, south, mid_x, mid_y),
            (mid_x, south, east, mid_y),
            (west, mid_y, mid_x, north),
            (mid_x, mid_y, east, north),
        ):
            yield from query_shape(url, shape.intersection(box(*bounds)), fields, depth + 1)


def line_pieces(clip):
    if clip is None or clip.is_empty:
        return []
    pieces = []
    for line in b.line_parts(clip):
        if line.length >= 1:
            pieces.append(line)
    return pieces


def placemark(name: str, detail: str, display: dict) -> str:
    body = geometry_kml(display)
    if not body:
        return ""
    desc = f"<description>{escape(detail)}</description>" if detail else ""
    return f"<Placemark><name>{escape(name)}</name>{desc}{body}</Placemark>"


def trim_to_placemark(path: Path) -> None:
    if not path.exists():
        return
    data = path.read_bytes()
    end_tag = b"</Placemark>"
    idx = data.rfind(end_tag)
    if idx < 0:
        return
    end = idx + len(end_tag)
    if end != len(data):
        path.write_bytes(data[:end])


def load_seen(path: Path) -> set:
    seen: set = set()
    if not path.exists():
        return seen
    with path.open("r", encoding="utf-8") as handle:
        for match in re.finditer(r"ID ([^<]+)", handle.read()):
            seen.add(match.group(1).strip())
    return seen


def read_progress(path: Path) -> int:
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8").strip()
    return int(text) if text.isdigit() else 0


def collect_parcels(shapes, buffer_p, buffer_prep, out_path: Path, start_tile: int, seen: set, kept: int) -> int:
    mode = "a" if start_tile > 1 else "w"
    with out_path.open(mode, encoding="utf-8") as handle:
        if mode == "w":
            handle.write(
                '<Folder><name>Property lines</name><visibility>1</visibility><open>0</open>'
                '<Style id="property-line"><LineStyle><color>ffeeeeee</color><width>1.2</width></LineStyle></Style>'
            )
        for index, shape in enumerate(shapes, start=1):
            if index < start_tile:
                continue
            tile_kept = 0
            scanned = 0
            b.log(f"  parcels tile {index}/{len(shapes)} start")
            for feature in query_shape(PARCELS, shape, "OBJECTID,GEO_ID,Prop_ID,OWNER_NAME,SITUS_ADDR,COUNTY"):
                attrs = feature.get("attributes") or {}
                oid = attrs.get("OBJECTID")
                geo = clean(attrs.get("GEO_ID"))
                prop = clean(attrs.get("Prop_ID")) or clean(attrs.get("PROP_ID"))
                # Blank GEO_ID values are a single space on this service, so they are not unique.
                if oid is None or oid in seen or (geo and geo in seen):
                    continue
                seen.add(oid)
                geom = b.feature_geom(feature)
                if geom is None:
                    continue
                try:
                    geom_p = b.project(geom, b.TO_TX)
                except Exception:
                    continue
                scanned += 1
                if scanned % 2000 == 0:
                    b.log(f"    scanned {scanned} kept {tile_kept}")
                    handle.flush()
                if not buffer_prep.intersects(geom_p):
                    continue
                try:
                    clip = geom_p.boundary.intersection(buffer_p)
                except Exception:
                    continue
                for piece in line_pieces(clip):
                    display = b.to_display(piece, 2)
                    if not display:
                        continue
                    county = clean(attrs.get("COUNTY"))
                    if county.isdigit():
                        county = ""
                    owner = clean(attrs.get("OWNER_NAME")) or f"Parcel {prop or oid}"
                    detail = " · ".join(
                        bit
                        for bit in [
                            county,
                            clean(attrs.get("SITUS_ADDR")),
                            f"ID {geo}" if geo else "",
                            f"OID {oid}",
                        ]
                        if bit
                    )
                    mark = placemark(owner, detail, display)
                    if not mark:
                        continue
                    handle.write(f'<Placemark><styleUrl>#property-line</styleUrl>{mark[11:]}')
                    kept += 1
                    tile_kept += 1
            handle.flush()
            b.log(f"  parcels tile {index}/{len(shapes)} kept {tile_kept} total {kept}")
            (out_path.parent / "parcels.done").write_text(str(index))
        handle.write("</Folder>")
        handle.flush()
    return kept


def load_row_ids(path: Path) -> set:
    seen: set = set()
    if not path.exists():
        return seen
    with path.open("r", encoding="utf-8") as handle:
        for match in re.finditer(r"FID (\d+)", handle.read()):
            seen.add(int(match.group(1)))
    return seen


def closed_folder(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - 32))
        return b"</Folder>" in handle.read()


def collect_row(shapes, buffer_p, buffer_prep, out_path: Path, start_tile: int = 1, seen: set | None = None, kept: int = 0) -> int:
    seen = seen or set()
    mode = "a" if start_tile > 1 else "w"
    with out_path.open(mode, encoding="utf-8") as handle:
        if mode == "w":
            handle.write(
                '<Folder><name>Right of way</name><visibility>1</visibility><open>0</open>'
                '<Style id="row-line"><LineStyle><color>ff00ddff</color><width>2.2</width></LineStyle></Style>'
            )
        for index, shape in enumerate(shapes, start=1):
            if index < start_tile:
                continue
            tile_kept = 0
            b.log(f"  row tile {index}/{len(shapes)} start")
            for feature in query_shape(ROW, shape, "FID,ROUTE_ID,COMMENTS,YEAR_RECOR"):
                attrs = feature.get("attributes") or {}
                raw_key = attrs.get("FID")
                key = int(raw_key) if raw_key is not None else None
                if key in seen:
                    continue
                seen.add(key)
                geom = b.feature_geom(feature)
                if geom is None:
                    continue
                try:
                    geom_p = b.project(geom, b.TO_TX)
                except Exception:
                    continue
                if not buffer_prep.intersects(geom_p):
                    continue
                try:
                    clip = geom_p.intersection(buffer_p)
                except Exception:
                    continue
                for piece in line_pieces(clip):
                    display = b.to_display(piece, 3)
                    if not display:
                        continue
                    route = clean(attrs.get("ROUTE_ID")) or "TxDOT right of way"
                    year = attrs.get("YEAR_RECOR")
                    detail = " · ".join(
                        bit
                        for bit in [
                            "TxDOT right-of-way line",
                            clean(attrs.get("COMMENTS")),
                            f"Recorded {year}" if year else "",
                            f"FID {key}" if key is not None else "",
                        ]
                        if bit
                    )
                    mark = placemark(route, detail, display)
                    if not mark:
                        continue
                    handle.write(f'<Placemark><styleUrl>#row-line</styleUrl>{mark[11:]}')
                    kept += 1
                    tile_kept += 1
            handle.flush()
            b.log(f"  row tile {index}/{len(shapes)} kept {tile_kept} total {kept}")
            (out_path.parent / "row.done").write_text(str(index))
        handle.write("</Folder>")
        handle.flush()
    return kept


def main() -> None:
    source = b.find_kmz(str(b.ROOT / "data" / "6_2_26_ATT_Texas_Path_EK.kmz"))
    _title, route, _markers, _segments = b.load_route_file(source)
    route_p = b.project(route, b.TO_TX)
    buffer_p = route_p.buffer(b.BUFFER_M, cap_style=1, join_style=1)
    buffer_prep = prep(buffer_p)
    shapes = corridor_shapes(route_p)
    b.log(f"Tiles {len(shapes)}")
    work = Path("/tmp/corridor-kml")
    work.mkdir(exist_ok=True)
    parcel_path = work / "property.xml"
    row_path = work / "row.xml"
    done = read_progress(work / "parcels.done")
    if parcel_path.exists() and done >= len(shapes) and closed_folder(parcel_path):
        parcels = parcel_path.read_bytes().count(b"<Placemark>")
        b.log(f"Property lines already complete ({parcels})")
    elif parcel_path.exists() and done > 0 and not closed_folder(parcel_path):
        trim_to_placemark(parcel_path)
        b.log(f"Resuming property lines at tile {done + 1}")
        seen = load_seen(parcel_path)
        b.log(f"  known parcel ids {len(seen)}")
        parcels = collect_parcels(
            shapes,
            buffer_p,
            buffer_prep,
            parcel_path,
            done + 1,
            seen,
            parcel_path.read_bytes().count(b"<Placemark>"),
        )
    else:
        b.log("Property lines")
        parcels = collect_parcels(shapes, buffer_p, buffer_prep, parcel_path, 1, set(), 0)
    row_done = read_progress(work / "row.done")
    if row_path.exists() and row_done >= len(shapes) and closed_folder(row_path):
        rows = row_path.read_bytes().count(b"<Placemark>")
        b.log(f"Right of way already complete ({rows})")
    elif row_path.exists() and row_done > 0 and not closed_folder(row_path):
        trim_to_placemark(row_path)
        b.log(f"Resuming right of way at tile {row_done + 1}")
        rows = collect_row(
            shapes,
            buffer_p,
            buffer_prep,
            row_path,
            row_done + 1,
            load_row_ids(row_path),
            row_path.read_bytes().count(b"<Placemark>"),
        )
    else:
        b.log("Right of way")
        rows = collect_row(shapes, buffer_p, buffer_prep, row_path)
    with zipfile.ZipFile(KMZ) as zf:
        kml = zf.read("doc.kml").decode("utf-8")
    for label in ("Property lines", "Right of way"):
        start = kml.find(f"<Folder><name>{label}</name>")
        if start != -1:
            end = kml.find("</Folder>", start)
            kml = kml[:start] + kml[end + len("</Folder>") :]
    extra = parcel_path.read_text(encoding="utf-8") + row_path.read_text(encoding="utf-8")
    note = (
        " Property lines are appraisal-parcel edges inside the 2,000-foot buffer. "
        "Right-of-way lines are TxDOT on-system ROW linework inside the same buffer. "
        "County and city street right of way that exists only as an easement, and is not in the TxDOT on-system layer, is not drawn."
    )
    if "Property lines are appraisal-parcel" not in kml:
        kml = kml.replace("</description>", escape(note) + "</description>", 1)
    if "</Document>" not in kml:
        raise SystemExit("KMZ document has no closing tag")
    kml = kml.replace("</Document>", extra + "</Document>", 1)
    tmp = KMZ.with_suffix(".kmz.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml.encode("utf-8"))
    tmp.replace(KMZ)
    b.log(f"Wrote {KMZ} parcels {parcels} row {rows} size {KMZ.stat().st_size/1024/1024:.1f} MB")


if __name__ == "__main__":
    main()
