# AT&T Texas path corridor

A map of the drawn AT&T Texas path with a **2,000-foot buffer on each side**, and the public jurisdictions and existing utilities that buffer touches.

The screen includes:

- State, county, and incorporated city
- Federal and other surface managers from the BLM National Surface Management Agency layer, including BLM, Bureau of Reclamation (BOR), Forest Service, Park Service, Fish and Wildlife, Indian Affairs, Army Corps, Defense, plus state and local public land
- TxDOT roads, split into state routes (IH, US, SH, FM, RM, loops, spurs, park, recreational, business, and toll), county roads, and city streets
- Existing utilities: electric transmission, natural gas, hydrocarbon gas liquids, petroleum products, crude oil, and rail

This is a desktop screen of published GIS. It is not a survey and it is not an 811 locate. Distribution power, water, sewer, and other telecom are not in these statewide layers.

## Run the app

```bash
npm install
npm run dev
```

Open the local URL printed by Next.js.

## Rebuild the screen

Put the route KMZ in `data/` or pass its path. The analysis reads the line geometry, buffers it 2,000 US survey feet in NAD83 / Texas Centric Albers (EPSG:3083), and queries Census, BLM, TxDOT, HIFLD, EIA, and USDOT services.

```bash
pip install -r requirements.txt
python3 analysis/build_corridor.py data/your-route.kmz
npm run dev
```

Outputs land in `public/data/` as `report.json` and GeoJSON layers. Reload the app after the script finishes.

`public/maplibre-gl-worker.js` is the MapLibre GL worker the map loads directly, so the route and buffer draw in the browser.
