export type BBox = [number, number, number, number];

export type PlaceRow = {
  id: string;
  name: string;
  detail: string;
  routeMiles: number;
  bufferAcres: number;
  fromMile: number | null;
  toMile: number | null;
  stations: string;
  bbox: BBox | null;
  state?: string;
  level?: string;
  agency?: string;
};

export type RoadRow = {
  id: string;
  name: string;
  group: "state" | "county" | "city" | "other";
  prefix: string;
  className: string;
  counties: string;
  crossings: number;
  bufferMiles: number;
  bbox: BBox | null;
};

export type UtilityRow = {
  id: string;
  kind: string;
  kindLabel: string;
  name: string;
  detail: string;
  crossings: number;
  bufferMiles: number;
  bbox: BBox | null;
  jurisdiction?: string;
  level?: string;
};

export type Report = {
  title: string;
  sourceFile: string;
  bufferFeet: number;
  crs: string;
  generatedAt: string;
  routeMiles: number;
  states: string[];
  bounds: BBox;
  summary: {
    counties: number;
    cities: number;
    unincorporatedMiles: number;
    federalAgencies: string[];
    stateLandMiles: number;
    localLandMiles: number;
    stateRoadCrossings: number;
    countyRoadCrossings: number;
    cityStreetCrossings: number;
    utilityCrossings: number;
    localUtilityCrossings: number;
  };
  segments?: { name: string; miles: number }[];
  counties: PlaceRow[];
  cities: PlaceRow[];
  land: PlaceRow[];
  roads: RoadRow[];
  utilities: UtilityRow[];
  markers: { name: string; lon: number; lat: number }[];
  sources: { name: string; detail: string }[];
  notes: string[];
  layerErrors: { layer: string; message: string }[];
};

export type LayerId =
  | "buffer"
  | "counties"
  | "cities"
  | "land"
  | "roads-state"
  | "roads-county"
  | "roads-city"
  | "roads-other"
  | "util-transmission"
  | "util-gas"
  | "util-hgl"
  | "util-products"
  | "util-crude"
  | "util-rail"
  | "util-local-water"
  | "util-local-sewer"
  | "util-local-storm"
  | "util-local-gas"
  | "util-local-county-storm"
  | "util-local-county-water"
  | "property-lines"
  | "row-lines"
  | "route"
  | "markers";

export const LAYER_OPTIONS: { id: LayerId; label: string; color: string; defaultOn: boolean }[] = [
  { id: "buffer", label: "2,000 ft buffer", color: "#d97706", defaultOn: true },
  { id: "route", label: "Route", color: "#111827", defaultOn: true },
  { id: "property-lines", label: "Parcels", color: "#7c3aed", defaultOn: true },
  { id: "row-lines", label: "Right of way", color: "#ca8a04", defaultOn: true },
  { id: "counties", label: "Counties", color: "#1d4e89", defaultOn: true },
  { id: "cities", label: "Cities", color: "#0f766e", defaultOn: true },
  { id: "land", label: "BLM, BOR, and other land", color: "#b45309", defaultOn: true },
  { id: "roads-state", label: "State roads", color: "#1d4ed8", defaultOn: true },
  { id: "roads-county", label: "County roads", color: "#9a3412", defaultOn: true },
  { id: "roads-city", label: "City streets", color: "#64748b", defaultOn: false },
  { id: "roads-other", label: "Other roads", color: "#78716c", defaultOn: false },
  { id: "util-transmission", label: "Electric transmission", color: "#dc2626", defaultOn: true },
  { id: "util-gas", label: "Natural gas", color: "#ea580c", defaultOn: true },
  { id: "util-hgl", label: "Gas liquids", color: "#ca8a04", defaultOn: true },
  { id: "util-products", label: "Petroleum products", color: "#7c3aed", defaultOn: true },
  { id: "util-crude", label: "Crude oil", color: "#78350f", defaultOn: true },
  { id: "util-rail", label: "Rail", color: "#0f172a", defaultOn: true },
  { id: "util-local-water", label: "City water", color: "#0284c7", defaultOn: true },
  { id: "util-local-sewer", label: "City sewer", color: "#4d7c0f", defaultOn: true },
  { id: "util-local-storm", label: "City storm", color: "#0891b2", defaultOn: true },
  { id: "util-local-gas", label: "City gas", color: "#a16207", defaultOn: true },
  { id: "util-local-county-storm", label: "County storm", color: "#0f766e", defaultOn: true },
  { id: "util-local-county-water", label: "County water", color: "#0369a1", defaultOn: true },
  { id: "markers", label: "KMZ points", color: "#be123c", defaultOn: true },
];
