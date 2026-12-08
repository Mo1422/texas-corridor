# Houston Texas 10-1 corridor

A map of the Houston Texas 10-1 route with a **2,000-foot buffer on each side**, and the public jurisdictions and existing utilities that buffer touches. Violet lines are private parcel edges. Gold lines are TxDOT right of way. The background can be gray, streets, satellite, or terrain.

The screen includes:

- State, county, and incorporated city
- Federal and other surface managers from the BLM National Surface Management Agency layer, including BLM, Bureau of Reclamation (BOR), Forest Service, Park Service, Fish and Wildlife, Indian Affairs, Army Corps, Defense, plus state and local public land
- TxDOT roads, split into state routes (IH, US, SH, FM, RM, loops, spurs, park, recreational, business, and toll), county roads, and city streets
- Existing utilities: electric transmission, natural gas, hydrocarbon gas liquids, petroleum products, crude oil, and rail
- City water, sewer, storm, and gas mains where that city publishes a line layer: Houston, San Antonio (SAWS water), Corpus Christi, Victoria, Rosenberg, El Campo, and Rockport
- Bee County water mains
- Harris County storm mains, where that published layer actually covers the corridor

This is a desktop screen of published GIS. It is not a survey and it is not an 811 locate. Service laterals, private lines, and distribution electric (CenterPoint, AEP, CPS Energy) are not in these layers. Cities and counties that do not publish a pipe inventory are absent, not clear.

## Password

No plugins. The password is a setting on the server, `SITE_PASSWORD`. When that variable is set, the map, the KMZ, and every data file ask for the password before they open. When it is unset, the site stays open, which is how it runs in local development.

```bash
SITE_PASSWORD='choose-a-password' npm run start
```

Give people the site address and that password. Changing the password signs everyone out.

Putting this on your own web address still needs a host and a domain in your name. This project cannot register those.

## Run the app

```bash
npm install
npm run dev
```

Open the local URL printed by Next.js.

A public copy without the password gate is published at https://mo1422.github.io/texas-corridor/ from the GitHub Actions workflow.

## Rebuild the screen

Put the route KMZ in `data/` or pass its path. That source file is not part of the published app. The analysis reads the line geometry, buffers it 2,000 US survey feet in NAD83 / Texas Centric Albers (EPSG:3083), and queries Census, BLM, TxDOT, HIFLD, EIA, USDOT, and the city utility services listed above. The road query is the state system and county roads.

```bash
pip install -r requirements.txt
python3 analysis/build_corridor.py data/Houston_texas_10-1.kmz
npm run dev
```

Outputs land in `public/data/` as `report.json` and GeoJSON layers. Reload the app after the script finishes.

```bash
python3 analysis/export_kmz.py
python3 analysis/add_property_row.py
```

That writes `public/data/att-texas-corridor.kmz`. Open it in Google Earth. Folders are the route, the 2,000-foot buffer, counties, cities, land, roads, utilities, property lines, and TxDOT right-of-way lines. Property lines are appraisal-parcel edges inside the buffer. Right-of-way lines are TxDOT on-system linework inside the same buffer. County and city street right of way that exists only as an easement is not in the file.

```bash
python3 analysis/export_stations.py
```

That writes `public/data/att-texas-corridor-stations.xlsx`. Each county, city, and public-land jurisdiction has its route length in US survey feet and miles, plus the station where the route enters and leaves. Every separate piece is on the Station detail sheet.

`public/maplibre-gl-worker.js` is the MapLibre GL worker the map loads directly, so the route and buffer draw in the browser.
