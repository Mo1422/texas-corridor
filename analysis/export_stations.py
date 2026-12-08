"""Write an Excel workbook of route length and stationing by jurisdiction.

Stations are US survey feet along the concatenated drawn path, including alternates.
Lengths are plan lengths in EPSG:3083, not slope distances.
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_corridor as b

OUT = b.ROOT / "public" / "data" / "att-texas-corridor-stations.xlsx"
SURVEY_FT = b.US_SURVEY_FOOT_M

HEADERS = [
    "Jurisdiction",
    "Kind",
    "State",
    "Length (US survey ft)",
    "Length (miles)",
    "Begin station",
    "End station",
    "Begin mile",
    "End mile",
    "Pieces",
    "All station ranges",
]

DETAIL_HEADERS = [
    "Jurisdiction",
    "Kind",
    "Piece",
    "Begin station",
    "End station",
    "Begin mile",
    "End mile",
    "Length (US survey ft)",
    "Length (miles)",
]


def feet(meters: float) -> float:
    return meters / SURVEY_FT


def miles(meters: float) -> float:
    return meters / b.MILE_M


def station(meters: float) -> str:
    total = feet(meters)
    whole = int(total // 100)
    rem = total - whole * 100
    return f"{whole}+{rem:05.2f}"


def ranges_text(runs: list[dict]) -> str:
    return ", ".join(f"{station(run['fromM'])}–{station(run['toM'])}" for run in runs)


def summary_row(name: str, kind: str, state: str, runs: list[dict], meters: float) -> list:
    ordered = sorted(runs, key=lambda run: run["fromM"])
    begin = ordered[0]["fromM"] if ordered else 0.0
    end = ordered[-1]["toM"] if ordered else 0.0
    return [
        name,
        kind,
        state,
        round(feet(meters), 2),
        round(miles(meters), 4),
        station(begin) if ordered else "",
        station(end) if ordered else "",
        round(miles(begin), 4) if ordered else None,
        round(miles(end), 4) if ordered else None,
        len(ordered),
        ranges_text(ordered),
    ]


def style_sheet(ws, headers: list[str], rows: list[list], table_name: str) -> None:
    header_fill = PatternFill("solid", fgColor="1F2937")
    header_font = Font(color="FFFFFF", bold=True, name="Calibri", size=11)
    thin = Border(
        left=Side(style="thin", color="E5E7EB"),
        right=Side(style="thin", color="E5E7EB"),
        top=Side(style="thin", color="E5E7EB"),
        bottom=Side(style="thin", color="E5E7EB"),
    )
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in rows:
        ws.append(row)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for cell in row:
            cell.font = Font(name="Calibri", size=11)
            cell.border = thin
            cell.alignment = Alignment(vertical="center")
    for col in range(1, len(headers) + 1):
        letter = get_column_letter(col)
        width = max(len(str(headers[col - 1])), *(len(str(ws.cell(r, col).value or "")) for r in range(2, ws.max_row + 1)))
        ws.column_dimensions[letter].width = min(max(width + 2, 12), 56)
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 30
    if ws.max_row > 1:
        ws.add_table(
            Table(
                displayName=table_name,
                ref=f"A1:{get_column_letter(len(headers))}{ws.max_row}",
                tableStyleInfo=TableStyleInfo(name="TableStyleMedium2", showRowStripes=True),
            )
        )
    number_formats = {
        "Length (US survey ft)": "#,##0.00",
        "Length (miles)": "0.0000",
        "Begin mile": "0.0000",
        "End mile": "0.0000",
    }
    for col, name in enumerate(headers, start=1):
        fmt = number_formats.get(name)
        if not fmt:
            continue
        for row in range(2, ws.max_row + 1):
            ws.cell(row, col).number_format = fmt
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.paperSize = ws.PAPERSIZE_TABLOID
    ws.oddHeader.left.text = "AT&T Texas path"
    ws.oddFooter.right.text = "Page &P of &N"
    ws.print_title_rows = "1:1"
    ws.page_setup.horizontalCentered = True
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def notes_sheet(ws, route_m: float) -> None:
    ws["A1"] = "AT&T Texas path — route length by jurisdiction"
    ws["A1"].font = Font(name="Calibri", bold=True, size=16)
    lines = [
        "Lengths are plan lengths in NAD83 / Texas Centric Albers (EPSG:3083). They are not field slope distances.",
        "Feet are US survey feet (1 ft = 1200/3937 m), the same foot used for the 2,000 ft buffer.",
        "A station is the distance along the concatenated drawn path from its start. 12+34.56 means 1,234.56 US survey feet.",
        "The drawn file includes three alternate pieces, so the total is longer than any single San Antonio–Houston path.",
        "Begin station and end station are the first entry and the last exit. Length is the sum of the pieces inside the jurisdiction, which is shorter when the route leaves and comes back.",
        "Every continuous piece is listed on the Station detail sheet.",
        f"Full drawn length: {feet(route_m):,.2f} US survey feet ({miles(route_m):,.4f} miles).",
        "Call 811 before excavation. This workbook is a desktop screen of published GIS.",
    ]
    for i, line in enumerate(lines, start=3):
        ws.cell(i, 1, line).font = Font(name="Calibri", size=12)
        ws.row_dimensions[i].height = 18
    ws.column_dimensions["A"].width = 140
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.page_setup.paperSize = ws.PAPERSIZE_TABLOID
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_area = "A1:A12"


def land_name(attrs):
    code = (attrs.get("ADMIN_AGENCY_CODE") or "").strip()
    if code in b.SKIP_AGENCIES:
        return None, None, None
    label, level = b.AGENCIES.get(code, (code or "Unlisted agency", "federal"))
    unit = b.clean_label(attrs.get("ADMIN_UNIT_NAME"))
    key = f"{code}|{unit or label}"
    detail = unit or {"federal": "Federal surface", "tribal": "Tribal surface", "state": "State surface", "local": "Local surface"}.get(level, "Surface")
    return key, (f"{label} — {unit}" if unit else label), detail


def main() -> None:
    source = b.find_kmz(str(b.ROOT / "data" / "6_2_26_ATT_Texas_Path_EK.kmz"))
    _title, route, _markers, _segments = b.load_route_file(source)
    route_p = b.project(route, b.TO_TX)
    buffer_p = route_p.buffer(b.BUFFER_M, cap_style=1, join_style=1)
    measurer = b.Measurer(route_p)
    boxes = b.envelopes_along(route_p)
    b.log(f"Route {measurer.miles(route_p.length)} mi, tiles {len(boxes)}")

    counties, _cf, _cg = b.screen_polygons(
        "counties",
        f"{b.TIGER}/State_County/MapServer/1/query",
        "GEOID,STATE,NAME,BASENAME",
        boxes,
        buffer_p,
        measurer,
        lambda a: (
            a.get("GEOID") or a.get("NAME"),
            a.get("NAME") or "County",
            b.STATE_FIPS.get(str(a.get("STATE") or ""), str(a.get("STATE") or "")),
        ),
        lambda a: {"level": "county", "state": b.STATE_FIPS.get(str(a.get("STATE") or ""), str(a.get("STATE") or ""))},
    )
    cities, _yf, city_geoms = b.screen_polygons(
        "cities",
        f"{b.TIGER}/Places_CouSub_ConCity_SubMCD/MapServer/4/query",
        "GEOID,NAME,BASENAME,LSADC,STATE",
        boxes,
        buffer_p,
        measurer,
        lambda a: (a.get("GEOID") or a.get("NAME"), a.get("NAME") or "City", "Incorporated place"),
        lambda a: {"level": "city", "state": b.STATE_FIPS.get(str(a.get("STATE") or ""), "")},
    )
    land, _lf, _lg = b.screen_polygons(
        "surface management",
        b.BLM,
        "ADMIN_AGENCY_CODE,ADMIN_UNIT_NAME,ADMIN_DEPT_CODE,ADMIN_ST",
        boxes,
        buffer_p,
        measurer,
        land_name,
        lambda a: {
            "agency": (a.get("ADMIN_AGENCY_CODE") or "").strip(),
            "level": b.AGENCIES.get((a.get("ADMIN_AGENCY_CODE") or "").strip(), ("", "federal"))[1],
        },
    )

    state_name = counties[0].get("state") if counties else "Texas"
    state_runs = [{"fromM": 0.0, "toM": route_p.length, "meters": route_p.length}]
    state_rows = [summary_row(state_name, "State", state_name, state_runs, route_p.length)]

    county_rows = [
        summary_row(row["name"], "County", row.get("state") or state_name, row["stationRuns"], row["routeMeters"])
        for row in counties
    ]
    city_rows = [
        summary_row(row["name"], "City", row.get("state") or state_name, row["stationRuns"], row["routeMeters"])
        for row in cities
    ]
    kind_label = {"federal": "Federal land", "tribal": "Tribal land", "state": "State land", "local": "Local public land"}
    land_rows = [
        summary_row(row["name"], kind_label.get(row.get("level"), "Public land"), state_name, row["stationRuns"], row["routeMeters"])
        for row in land
        if row["routeMeters"] >= 1
    ]

    city_parts = [geom for _name, geom in city_geoms if geom is not None and not geom.is_empty]
    if city_parts:
        outside_geom = route_p.difference(b.union_all(city_parts))
        outside_m, outside_pairs = measurer.overlap(outside_geom)
    else:
        outside_m, outside_pairs = route_p.length, [(0.0, route_p.length, route_p.length)]
    outside_runs = [{"fromM": lo, "toM": hi, "meters": length} for lo, hi, length in outside_pairs]
    city_rows.append(summary_row("Outside incorporated places", "Unincorporated", state_name, outside_runs, outside_m))

    detail = []
    groups = [("State", state_rows, [{"name": state_name, "stationRuns": state_runs, "kind": "State"}])]
    named = [
        ("County", counties),
        ("City", cities),
        ("Land", land),
    ]
    for kind, rows in named:
        for row in rows:
            label = kind_label.get(row.get("level"), kind) if kind == "Land" else kind
            for index, run in enumerate(row["stationRuns"], start=1):
                detail.append(
                    [
                        row["name"],
                        label,
                        index,
                        station(run["fromM"]),
                        station(run["toM"]),
                        round(miles(run["fromM"]), 4),
                        round(miles(run["toM"]), 4),
                        round(feet(run["meters"]), 2),
                        round(miles(run["meters"]), 4),
                    ]
                )
    for index, run in enumerate(outside_runs, start=1):
        detail.append(
            [
                "Outside incorporated places",
                "Unincorporated",
                index,
                station(run["fromM"]),
                station(run["toM"]),
                round(miles(run["fromM"]), 4),
                round(miles(run["toM"]), 4),
                round(feet(run["meters"]), 2),
                round(miles(run["meters"]), 4),
            ]
        )
    detail.sort(key=lambda row: (row[5], row[0]))

    book = Workbook()
    notes = book.active
    notes.title = "Notes"
    notes_sheet(notes, route_p.length)
    sheets = [
        ("State", state_rows, "StateTable"),
        ("Counties", county_rows, "CountyTable"),
        ("Cities", city_rows, "CityTable"),
        ("Public land", land_rows, "LandTable"),
    ]
    for title, rows, table in sheets:
        ws = book.create_sheet(title)
        style_sheet(ws, HEADERS, rows, table)
    detail_ws = book.create_sheet("Station detail")
    style_sheet(detail_ws, DETAIL_HEADERS, detail, "StationDetail")
    book.properties.title = "AT&T Texas path jurisdiction stationing"
    book.properties.creator = "AT&T Texas path corridor"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    book.save(OUT)
    b.log(f"Wrote {OUT}")
    b.log(f"Counties {len(counties)}, cities {len(cities)}, land {len(land)}, outside ft {feet(outside_m):.1f}")


if __name__ == "__main__":
    main()
