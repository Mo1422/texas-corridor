"use client";

import { useEffect, useMemo, useState } from "react";
import { CorridorMap } from "@/components/corridor-map";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { withBase } from "@/lib/base-path";
import { LAYER_OPTIONS, type BBox, type LayerId, type PlaceRow, type Report, type RoadRow, type UtilityRow } from "@/lib/types";
import { cn } from "@/lib/utils";

const ROAD_GROUPS = [
  { id: "all", label: "All" },
  { id: "state", label: "State" },
  { id: "county", label: "County" },
  { id: "city", label: "City" },
  { id: "other", label: "Other" },
] as const;

function miles(value: number | null | undefined) {
  if (value == null) return "—";
  return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function eastern(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function matches(query: string, values: Array<string | number | null | undefined>) {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return values.some((value) => String(value ?? "").toLowerCase().includes(needle));
}

function initialVisible(): Record<LayerId, boolean> {
  return Object.fromEntries(LAYER_OPTIONS.map((layer) => [layer.id, layer.defaultOn])) as Record<LayerId, boolean>;
}

export function CorridorApp() {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [visible, setVisible] = useState(initialVisible);
  const [focus, setFocus] = useState<BBox | null>(null);
  const [query, setQuery] = useState("");
  const [roadGroup, setRoadGroup] = useState<(typeof ROAD_GROUPS)[number]["id"]>("all");
  const [utilityKind, setUtilityKind] = useState("all");

  useEffect(() => {
    let cancelled = false;
    fetch(withBase("/data/report.json"))
      .then(async (response) => {
        if (!response.ok) throw new Error("Corridor data is not built yet.");
        return response.json() as Promise<Report>;
      })
      .then((data) => {
        if (!cancelled) setReport(data);
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(reason instanceof Error ? reason.message : "Could not read the corridor.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const utilityKinds = useMemo(() => {
    const kinds = new Map<string, string>();
    for (const row of report?.utilities ?? []) kinds.set(row.kind, row.kindLabel);
    return Array.from(kinds, ([id, label]) => ({ id, label }));
  }, [report]);

  const counties = (report?.counties ?? []).filter((row) => matches(query, [row.name, row.detail, row.state, row.stations]));
  const cities = (report?.cities ?? []).filter((row) => matches(query, [row.name, row.detail, row.stations]));
  const land = (report?.land ?? []).filter((row) => matches(query, [row.name, row.detail, row.agency, row.level, row.stations]));
  const roads = (report?.roads ?? []).filter((row) => {
    if (roadGroup !== "all" && row.group !== roadGroup) return false;
    return matches(query, [row.name, row.className, row.prefix, row.counties, row.group]);
  });
  const utilities = (report?.utilities ?? []).filter((row) => {
    if (utilityKind !== "all" && row.kind !== utilityKind) return false;
    return matches(query, [row.name, row.detail, row.kindLabel]);
  });

  if (error) {
    return (
      <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-3 px-6">
        <h1 className="text-2xl font-semibold tracking-tight">Houston Texas 10-1 corridor</h1>
        <p className="text-sm leading-relaxed text-muted-foreground">
          The screen is a 2,000-foot buffer on each side of the drawn path, then counties, cities, BLM and Bureau of Reclamation land, state and county roads, transmission and pipeline crossings, and city water, sewer, storm, and gas mains where a city publishes them. The route file was not available to measure, so there is no corridor to draw yet.
        </p>
        <p className="text-sm">{error}</p>
      </main>
    );
  }

  if (!report) {
    return (
      <main className="flex min-h-dvh items-center justify-center text-sm text-muted-foreground">
        Reading the corridor…
      </main>
    );
  }

  const summary = report.summary;

  return (
    <main className="flex h-dvh min-h-0 flex-col lg:flex-row">
      <section className="relative order-1 h-[46dvh] min-h-[280px] lg:order-2 lg:h-auto lg:min-h-0 lg:flex-1">
        <CorridorMap bounds={report.bounds} focus={focus} visible={visible} />
        <div className="pointer-events-none absolute top-3 left-3 max-w-[240px] rounded-lg border bg-background/92 px-3 py-2 text-xs shadow-sm">
          <div className="font-medium">2,000 ft each side</div>
          <div className="text-muted-foreground">Amber band is the screen. Click a row to frame it.</div>
        </div>
      </section>

      <aside className="order-2 flex min-h-0 flex-1 flex-col border-t bg-background lg:order-1 lg:w-[460px] lg:flex-none lg:border-t-0 lg:border-r">
        <div className="space-y-3 border-b px-4 py-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Corridor screen</p>
              <h1 className="text-lg leading-tight font-semibold">{report.title}</h1>
              <p className="mt-1 text-xs text-muted-foreground">
                {report.sourceFile} · {report.states.join(", ") || "State from the counties crossed"} · built {eastern(report.generatedAt)} ET
              </p>
            </div>
            <div className="flex shrink-0 gap-2">
              <a href={withBase("/data/att-texas-corridor-stations.xlsx")} download className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
                Excel
              </a>
              <a href={withBase("/data/att-texas-corridor.kmz")} download className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
                KMZ
              </a>
              <a href={withBase("/data/report.json")} download className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
                JSON
              </a>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
            <Stat label="Route" value={`${miles(report.routeMiles)} mi`} />
            <Stat label="Counties" value={String(summary.counties)} />
            <Stat label="Cities" value={String(summary.cities)} />
            <Stat label="State road crossings" value={String(summary.stateRoadCrossings)} />
            <Stat label="County road crossings" value={String(summary.countyRoadCrossings)} />
            <Stat label="Utility crossings" value={String(summary.utilityCrossings)} />
            <Stat label="City utility crossings" value={String(summary.localUtilityCrossings ?? 0)} />
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            {miles(summary.unincorporatedMiles)} miles are outside incorporated cities.
            {summary.federalAgencies.length
              ? ` Federal or tribal surface: ${summary.federalAgencies.join(", ")}.`
              : " No BLM, BOR, forest, park, refuge, or other federal surface manager intersects the corridor."}
            {summary.stateLandMiles > 0 ? ` State land ${miles(summary.stateLandMiles)} mi.` : ""}
            {summary.localLandMiles > 0 ? ` Local public land ${miles(summary.localLandMiles)} mi.` : ""}
          </p>
          {report.layerErrors.length > 0 && (
            <p className="rounded-md border border-destructive/30 bg-destructive/10 px-2 py-1.5 text-xs text-destructive">
              {report.layerErrors.map((item) => `${item.layer} did not load`).join(". ")}. Counts for those layers are incomplete.
            </p>
          )}
        </div>

        <div className="max-h-36 overflow-y-auto border-b px-4 py-2">
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {LAYER_OPTIONS.map((layer) => (
              <label key={layer.id} className="flex items-center gap-2 text-xs">
                <Switch
                  size="sm"
                  checked={visible[layer.id]}
                  onCheckedChange={(checked) => setVisible((current) => ({ ...current, [layer.id]: checked }))}
                />
                <span className="inline-block size-2.5 rounded-sm" style={{ background: layer.color }} />
                <span>{layer.label}</span>
              </label>
            ))}
          </div>
        </div>

        <div className="flex min-h-0 flex-1 flex-col px-4 py-3">
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Filter the list"
            className="mb-2"
            aria-label="Filter the list"
          />
          <Tabs defaultValue="counties" className="min-h-0 flex-1">
            <TabsList className="w-full">
              <TabsTrigger value="counties">Counties</TabsTrigger>
              <TabsTrigger value="cities">Cities</TabsTrigger>
              <TabsTrigger value="land">Land</TabsTrigger>
              <TabsTrigger value="roads">Roads</TabsTrigger>
              <TabsTrigger value="utilities">Utilities</TabsTrigger>
            </TabsList>
            <TabsContent value="counties" className="min-h-0 overflow-auto">
              <PlaceTable rows={counties} onFocus={setFocus} empty="No county intersects the buffer." />
            </TabsContent>
            <TabsContent value="cities" className="min-h-0 overflow-auto">
              <PlaceTable rows={cities} onFocus={setFocus} empty="No incorporated city intersects the buffer." />
            </TabsContent>
            <TabsContent value="land" className="min-h-0 overflow-auto">
              <PlaceTable
                rows={land}
                onFocus={setFocus}
                empty="No BLM, BOR, state, or other mapped public land intersects the buffer."
                showLevel
              />
            </TabsContent>
            <TabsContent value="roads" className="min-h-0 overflow-auto">
              <div className="mb-2 flex flex-wrap gap-1">
                {ROAD_GROUPS.map((group) => (
                  <Button
                    key={group.id}
                    size="xs"
                    variant={roadGroup === group.id ? "default" : "outline"}
                    onClick={() => setRoadGroup(group.id)}
                  >
                    {group.label}
                  </Button>
                ))}
              </div>
              <RoadTable rows={roads} onFocus={setFocus} />
            </TabsContent>
            <TabsContent value="utilities" className="min-h-0 overflow-auto">
              <div className="mb-2 flex flex-wrap gap-1">
                <Button size="xs" variant={utilityKind === "all" ? "default" : "outline"} onClick={() => setUtilityKind("all")}>
                  All
                </Button>
                {utilityKinds.map((kind) => (
                  <Button
                    key={kind.id}
                    size="xs"
                    variant={utilityKind === kind.id ? "default" : "outline"}
                    onClick={() => setUtilityKind(kind.id)}
                  >
                    {kind.label}
                  </Button>
                ))}
              </div>
              <UtilityTable rows={utilities} onFocus={setFocus} />
            </TabsContent>
          </Tabs>
          <details className="mt-2 text-xs text-muted-foreground">
            <summary className="cursor-pointer font-medium text-foreground">Sources and limits</summary>
            <ul className="mt-2 space-y-1.5">
              {report.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
              {report.sources.map((source) => (
                <li key={source.name}>
                  <span className="font-medium text-foreground">{source.name}. </span>
                  {source.detail}
                </li>
              ))}
            </ul>
          </details>
        </div>
      </aside>
    </main>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-card px-2.5 py-1.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium tabular-nums">{value}</div>
    </div>
  );
}

function PlaceTable({
  rows,
  onFocus,
  empty,
  showLevel = false,
}: {
  rows: PlaceRow[];
  onFocus: (bbox: BBox) => void;
  empty: string;
  showLevel?: boolean;
}) {
  if (!rows.length) return <p className="py-6 text-sm text-muted-foreground">{empty}</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Name</TableHead>
          <TableHead className="text-right">Route mi</TableHead>
          <TableHead>Station</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id} className="cursor-pointer" onClick={() => row.bbox && onFocus(row.bbox)}>
            <TableCell>
              <div className="font-medium">{row.name}</div>
              <div className="text-xs text-muted-foreground">
                {showLevel && row.level ? <Badge variant="outline" className="mr-1">{row.level}</Badge> : null}
                {row.detail}
                {row.bufferAcres ? ` · ${row.bufferAcres.toLocaleString()} ac in the buffer` : ""}
              </div>
            </TableCell>
            <TableCell className="text-right tabular-nums">{miles(row.routeMiles)}</TableCell>
            <TableCell className="text-xs tabular-nums">{row.stations || (row.routeMiles ? "—" : "buffer only")}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function RoadTable({ rows, onFocus }: { rows: RoadRow[]; onFocus: (bbox: BBox) => void }) {
  if (!rows.length) return <p className="py-6 text-sm text-muted-foreground">No roads in this filter intersect the buffer.</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Road</TableHead>
          <TableHead className="text-right">Crossings</TableHead>
          <TableHead className="text-right">In buffer</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id} className="cursor-pointer" onClick={() => row.bbox && onFocus(row.bbox)}>
            <TableCell>
              <div className="font-medium">{row.name}</div>
              <div className="text-xs text-muted-foreground">
                {row.className}
                {row.counties !== "—" ? ` · ${row.counties}` : ""}
              </div>
            </TableCell>
            <TableCell className="text-right tabular-nums">{row.crossings}</TableCell>
            <TableCell className="text-right tabular-nums">{miles(row.bufferMiles)} mi</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function UtilityTable({ rows, onFocus }: { rows: UtilityRow[]; onFocus: (bbox: BBox) => void }) {
  if (!rows.length) {
    return <p className="py-6 text-sm text-muted-foreground">No transmission, pipeline, rail, or published city main in this filter intersects the buffer.</p>;
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Utility</TableHead>
          <TableHead className="text-right">Crossings</TableHead>
          <TableHead className="text-right">In buffer</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id} className="cursor-pointer" onClick={() => row.bbox && onFocus(row.bbox)}>
            <TableCell>
              <div className="font-medium">{row.name}</div>
              <div className="text-xs text-muted-foreground">
                {row.kindLabel}
                {row.jurisdiction ? ` · ${row.jurisdiction}` : ""}
                {row.detail ? ` · ${row.detail}` : ""}
              </div>
            </TableCell>
            <TableCell className="text-right tabular-nums">{row.crossings}</TableCell>
            <TableCell className="text-right tabular-nums">{miles(row.bufferMiles)} mi</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
