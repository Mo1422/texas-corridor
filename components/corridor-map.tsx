"use client";

import { useEffect, useRef } from "react";
import { Map, MapMouseEvent, NavigationControl, Popup, ScaleControl, setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

let workerConfigured = false;

function configureWorker() {
  if (workerConfigured) return;
  setWorkerUrl("/maplibre-gl-worker.js");
  workerConfigured = true;
}
import type { BBox, LayerId } from "@/lib/types";

type Props = {
  bounds: BBox | null;
  focus: BBox | null;
  visible: Record<LayerId, boolean>;
};

const LINE_LAYERS: { id: LayerId; color: string; width: number }[] = [
  { id: "roads-other", color: "#78716c", width: 1.4 },
  { id: "roads-city", color: "#64748b", width: 1.4 },
  { id: "roads-county", color: "#9a3412", width: 2 },
  { id: "roads-state", color: "#1d4ed8", width: 2.4 },
  { id: "util-local-county-storm", color: "#0f766e", width: 1.7 },
  { id: "util-local-county-water", color: "#0369a1", width: 1.8 },
  { id: "util-local-storm", color: "#0891b2", width: 1.5 },
  { id: "util-local-sewer", color: "#4d7c0f", width: 1.5 },
  { id: "util-local-water", color: "#0284c7", width: 1.6 },
  { id: "util-local-gas", color: "#a16207", width: 1.8 },
  { id: "util-rail", color: "#0f172a", width: 2 },
  { id: "util-crude", color: "#78350f", width: 2.6 },
  { id: "util-products", color: "#7c3aed", width: 2.6 },
  { id: "util-hgl", color: "#ca8a04", width: 2.6 },
  { id: "util-gas", color: "#ea580c", width: 2.6 },
  { id: "util-transmission", color: "#dc2626", width: 2.6 },
];

async function loadGeo(url: string) {
  const response = await fetch(url);
  if (!response.ok) {
    return { type: "FeatureCollection" as const, features: [] };
  }
  return response.json();
}

function popupNode(properties: Record<string, unknown>) {
  const root = document.createElement("div");
  root.style.font = "12px/1.4 ui-sans-serif, system-ui, sans-serif";
  root.style.maxWidth = "220px";
  const name = document.createElement("div");
  name.style.fontWeight = "650";
  name.textContent = String(properties.name || "Feature");
  root.appendChild(name);
  const detail = properties.detail || properties.kindLabel;
  if (detail) {
    const line = document.createElement("div");
    line.textContent = String(detail);
    root.appendChild(line);
  }
  if (properties.routeMiles != null && properties.routeMiles !== "") {
    const line = document.createElement("div");
    line.textContent = `${properties.routeMiles} mi on the route`;
    root.appendChild(line);
  }
  if (properties.stations) {
    const line = document.createElement("div");
    line.textContent = `Station ${properties.stations}`;
    root.appendChild(line);
  }
  return root;
}

export function CorridorMap({ bounds, focus, visible }: Props) {
  const container = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<Map | null>(null);
  const visibleRef = useRef(visible);

  useEffect(() => {
    visibleRef.current = visible;
  }, [visible]);

  useEffect(() => {
    if (!container.current || mapRef.current) return;
    configureWorker();
    const map = new Map({
      container: container.current,
      style: {
        version: 8,
        sources: {
          basemap: {
            type: "raster",
            tiles: [
              "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
            attribution: "Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS user community",
          },
          labels: {
            type: "raster",
            tiles: [
              "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
          },
        },
        layers: [
          { id: "basemap", type: "raster", source: "basemap" },
          { id: "labels", type: "raster", source: "labels" },
        ],
      },
      bounds: bounds
        ? [
            [bounds[0], bounds[1]],
            [bounds[2], bounds[3]],
          ]
        : undefined,
      fitBoundsOptions: { padding: 36 },
      center: [-99.5, 31.5],
      zoom: 5,
      attributionControl: { compact: true },
    });
    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new ScaleControl({ maxWidth: 120, unit: "imperial" }), "bottom-left");
    mapRef.current = map;

    const popup = new Popup({ closeButton: false, offset: 10 });
    const interactive: string[] = [];
    let cancelled = false;

    map.on("load", async () => {
      const files: { id: string; url: string }[] = [
        { id: "buffer", url: "/data/buffer.geojson" },
        { id: "counties", url: "/data/counties.geojson" },
        { id: "cities", url: "/data/cities.geojson" },
        { id: "land", url: "/data/land.geojson" },
        ...LINE_LAYERS.map((layer) => ({
          id: layer.id,
          url: `/data/${layer.id}.geojson`,
        })),
        { id: "route", url: "/data/route.geojson" },
        { id: "markers", url: "/data/markers.geojson" },
      ];
      const data = await Promise.all(files.map(async (file) => ({ ...file, geo: await loadGeo(file.url) })));
      if (cancelled) return;

      for (const file of data) {
        map.addSource(file.id, { type: "geojson", data: file.geo });
      }

      const show = (id: LayerId) => (visibleRef.current[id] ? "visible" : "none");

      map.addLayer({
        id: "buffer-fill",
        type: "fill",
        source: "buffer",
        layout: { visibility: show("buffer") },
        paint: { "fill-color": "#d97706", "fill-opacity": 0.16 },
      });
      map.addLayer({
        id: "buffer-line",
        type: "line",
        source: "buffer",
        layout: { visibility: show("buffer") },
        paint: { "line-color": "#b45309", "line-width": 1.2, "line-dasharray": [2, 1.2] },
      });
      map.addLayer({
        id: "counties-fill",
        type: "fill",
        source: "counties",
        layout: { visibility: show("counties") },
        paint: { "fill-color": "#1d4e89", "fill-opacity": 0.16 },
      });
      map.addLayer({
        id: "counties-line",
        type: "line",
        source: "counties",
        layout: { visibility: show("counties") },
        paint: { "line-color": "#1d4e89", "line-width": 1.4 },
      });
      map.addLayer({
        id: "cities-fill",
        type: "fill",
        source: "cities",
        layout: { visibility: show("cities") },
        paint: { "fill-color": "#0f766e", "fill-opacity": 0.22 },
      });
      map.addLayer({
        id: "cities-line",
        type: "line",
        source: "cities",
        layout: { visibility: show("cities") },
        paint: { "line-color": "#0f766e", "line-width": 1.2 },
      });
      map.addLayer({
        id: "land-fill",
        type: "fill",
        source: "land",
        layout: { visibility: show("land") },
        paint: {
          "fill-color": [
            "match",
            ["get", "agency"],
            "BLM",
            "#e3b23c",
            "USBR",
            "#2563eb",
            "USFS",
            "#15803d",
            "NPS",
            "#7c3aed",
            "FWS",
            "#0f766e",
            "BIA",
            "#c2410c",
            "USACE",
            "#9f1239",
            "DOD",
            "#475569",
            "ARMY",
            "#475569",
            "NAVY",
            "#1e3a8a",
            "USAF",
            "#1d4ed8",
            "USMC",
            "#7f1d1d",
            "ST",
            "#65a30d",
            "LG",
            "#a16207",
            "#b45309",
          ],
          "fill-opacity": 0.45,
        },
      });
      map.addLayer({
        id: "land-line",
        type: "line",
        source: "land",
        layout: { visibility: show("land") },
        paint: { "line-color": "#44403c", "line-width": 0.8 },
      });

      for (const layer of LINE_LAYERS) {
        map.addLayer({
          id: `${layer.id}-line`,
          type: "line",
          source: layer.id,
          layout: { visibility: show(layer.id), "line-cap": "round", "line-join": "round" },
          paint: { "line-color": layer.color, "line-width": layer.width },
        });
        interactive.push(`${layer.id}-line`);
      }

      map.addLayer({
        id: "route-line",
        type: "line",
        source: "route",
        layout: { visibility: show("route"), "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#111827", "line-width": 3.2 },
      });
      map.addLayer({
        id: "markers-circle",
        type: "circle",
        source: "markers",
        layout: { visibility: show("markers") },
        paint: {
          "circle-radius": 5,
          "circle-color": "#be123c",
          "circle-stroke-color": "#fff",
          "circle-stroke-width": 1.5,
        },
      });

      interactive.push(
        "buffer-fill",
        "counties-fill",
        "cities-fill",
        "land-fill",
        "route-line",
        "markers-circle",
      );
      if (map.getLayer("labels")) map.moveLayer("labels");

      map.on("mousemove", (event: MapMouseEvent) => {
        const hits = map.queryRenderedFeatures(event.point, { layers: interactive });
        map.getCanvas().style.cursor = hits.length ? "pointer" : "";
      });
      map.on("click", (event: MapMouseEvent) => {
        const hits = map.queryRenderedFeatures(event.point, { layers: interactive });
        if (!hits.length) {
          popup.remove();
          return;
        }
        const properties = (hits[0].properties || {}) as Record<string, unknown>;
        popup.setLngLat(event.lngLat).setDOMContent(popupNode(properties)).addTo(map);
      });
    });

    return () => {
      cancelled = true;
      popup.remove();
      map.remove();
      mapRef.current = null;
    };
    // The map is created once. Bounds applied on first construct; later focus is a separate effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus) return;
    map.fitBounds(
      [
        [focus[0], focus[1]],
        [focus[2], focus[3]],
      ],
      { padding: 56, maxZoom: 15, duration: 700 },
    );
  }, [focus]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.isStyleLoaded()) return;
    const pairs: [string, LayerId][] = [
      ["buffer-fill", "buffer"],
      ["buffer-line", "buffer"],
      ["counties-fill", "counties"],
      ["counties-line", "counties"],
      ["cities-fill", "cities"],
      ["cities-line", "cities"],
      ["land-fill", "land"],
      ["land-line", "land"],
      ["route-line", "route"],
      ["markers-circle", "markers"],
      ...LINE_LAYERS.map((layer) => [`${layer.id}-line`, layer.id] as [string, LayerId]),
    ];
    for (const [layerName, id] of pairs) {
      if (!map.getLayer(layerName)) continue;
      map.setLayoutProperty(layerName, "visibility", visible[id] ? "visible" : "none");
    }
  }, [visible]);

  return <div ref={container} className="h-full w-full" />;
}
