"""Write map layers for parcel edges and TxDOT right-of-way lines.

These layers already live in the corridor KMZ. The web map reads GeoJSON,
so this copies those two folders into public/data.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
KMZ = ROOT / "public" / "data" / "att-texas-corridor.kmz"
NS = "{http://www.opengis.net/kml/2.2}"


def features(root: ET.Element, folder_name: str) -> list[dict]:
    out = []
    for folder in root.iter(f"{NS}Folder"):
        if folder.findtext(f"{NS}name") != folder_name:
            continue
        for mark in folder.findall(f"{NS}Placemark"):
            raw = mark.findtext(f".//{NS}coordinates")
            if not raw:
                continue
            coords = []
            for pair in raw.split():
                parts = pair.split(",")
                if len(parts) < 2:
                    continue
                coords.append([round(float(parts[0]), 6), round(float(parts[1]), 6)])
            if len(coords) < 2:
                continue
            out.append(
                {
                    "type": "Feature",
                    "properties": {
                        "name": mark.findtext(f"{NS}name") or "",
                        "detail": mark.findtext(f"{NS}description") or "",
                    },
                    "geometry": {"type": "LineString", "coordinates": coords},
                }
            )
    return out


def main() -> None:
    with zipfile.ZipFile(KMZ) as zf:
        root = ET.fromstring(zf.read("doc.kml"))
    layers = {
        "property-lines.geojson": "Property lines",
        "row-lines.geojson": "Right of way",
    }
    out_dir = ROOT / "public" / "data"
    for filename, folder_name in layers.items():
        collection = {"type": "FeatureCollection", "features": features(root, folder_name)}
        path = out_dir / filename
        path.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
        print(f"{filename} {len(collection['features'])} {path.stat().st_size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
