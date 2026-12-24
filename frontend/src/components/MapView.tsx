import maplibregl, { type ExpressionSpecification, type GeoJSONSource, type MapGeoJSONFeature } from "maplibre-gl";
// The classic build (the package's "exports" map hides it): MapLibre's worker
// loads the plugin with importScripts. `?url` emits it as its own asset.
import rtlTextPluginUrl from "../../node_modules/@mapbox/mapbox-gl-rtl-text/dist/mapbox-gl-rtl-text.js?url";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../i18n";
import { LEVEL_COLORS, RISK, UNKNOWN_COLOR, duration, esc, km, num, routeName, when } from "../lib/format";
import { reading, reason, visibility } from "../lib/risk";
import { pointAlong, truckAt } from "../lib/track";
import { api } from "../lib/api";
import type { Checkpoint, Heatmap, MapClosure, Plan, RouteStop } from "../types";
import { STOP_COLORS } from "../lib/stops";

// Arabic and Urdu place names need shaping and bidi reordering, which
// MapLibre leaves to this plugin. It is bundled (no CDN) and fetched lazily,
// only once a label in a right-to-left script is on screen.
if (maplibregl.getRTLTextPluginStatus() === "unavailable") {
  maplibregl.setRTLTextPlugin(rtlTextPluginUrl, true).catch((e: unknown) => console.warn("RTL text plugin failed", e));
}

const STYLE_URL = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

interface Props {
  plan: Plan | null;
  selectedId: string | null;
  pois: RouteStop[] | null; // fuel, rest areas and weighbridges along the selected route
  hoveredRouteId: string | null;
  heatmap: Heatmap | null;
  showHeatmap: boolean;
  hour: number;
  activeCheckpoint: number | null;
  focus: Checkpoint | null;
  bottomInset: number; // px hidden behind the forecast dock
  theme: "light" | "dark";
  onSelectRoute: (id: string) => void;
  onHoverCheckpoint: (index: number | null) => void;
}

/** Linear blend between the two forecast hours around `hour`, so the slider glides. */
function heatValue(hour: number, maxHour: number): ExpressionSpecification {
  const h0 = Math.max(0, Math.min(maxHour, Math.floor(hour)));
  const h1 = Math.min(maxHour, h0 + 1);
  const f = Math.min(1, Math.max(0, hour - h0));
  return ["+", ["*", ["get", `h${h0}`], 1 - f], ["*", ["get", `h${h1}`], f]];
}

function heatColor(hour: number, maxHour: number): ExpressionSpecification {
  return [
    "interpolate",
    ["linear"],
    heatValue(hour, maxHour),
    -1, "rgba(0,0,0,0)",
    0, "rgba(79,154,108,0)",
    0.7, "rgba(79,154,108,0.10)",
    1, "rgba(217,169,43,0.38)",
    2, "rgba(220,116,40,0.52)",
    3, "rgba(194,56,44,0.62)",
    4, "rgba(90,29,60,0.72)",
  ];
}

const levelColorExpr: ExpressionSpecification = [
  "match",
  ["get", "level"],
  0, LEVEL_COLORS[0],
  1, LEVEL_COLORS[1],
  2, LEVEL_COLORS[2],
  3, LEVEL_COLORS[3],
  4, LEVEL_COLORS[4],
  UNKNOWN_COLOR,
];

function popupHtml(f: MapGeoJSONFeature, plan: Plan): string {
  const route = plan.routes.find((r) => r.id === f.properties.routeId);
  const cp = route?.checkpoints[f.properties.idx as number];
  if (!route || !cp) return "";
  const t = i18n.t.bind(i18n);
  const w = cp.weather;
  const color = cp.risk ? RISK[cp.risk.key].color : UNKNOWN_COLOR;
  const row = (name: string, value: string) =>
    `<tr><td class="py-0.5 pe-2 text-muted">${esc(name)}</td><td><bdi>${esc(value)}</bdi></td></tr>`;
  const rows = w
    ? [
        row(t("factors.wind"), `${reading("wind", w.wind_kmh)} · ${t("map.gust", { v: num(w.gust_kmh) })}`),
        w.temp_c != null ? row(t("map.temp"), reading("heat", w.temp_c)) : "",
        w.visibility_m != null ? row(t("factors.visibility"), visibility(w.visibility_m)) : "",
        row(t("factors.rain"), reading("rain", w.rain_mm_hr)),
        w.snow_cm_hr > 0 ? row(t("factors.snow"), reading("snow", w.snow_cm_hr)) : "",
        w.dust_ugm3 != null ? row(t("factors.dust"), reading("dust", w.dust_ugm3)) : "",
        w.flood_mm_6h > 0 ? row(t("factors.flood"), reading("flood", w.flood_mm_6h)) : "",
      ].join("")
    : "";
  const loadNote = cp.risk?.load_adjusted ? `<div class="mt-1 text-xs font-medium text-danger">${esc(t("map.raised"))}</div>` : "";
  const level = cp.risk ? t(`risk.${cp.risk.key}`) : t("map.noForecast");
  return `
    <div class="text-ink" dir="${i18n.dir()}">
      <div class="flex items-center gap-2 text-xs text-muted"><span class="rounded px-1.5 py-px font-semibold text-white" style="background:${esc(color)}">${esc(level)}</span>
      <span>${esc(t("map.at", { route: routeName(route.name), km: num(cp.km) }))}</span></div>
      <div class="mt-1 font-display text-[17px] font-semibold">${esc(when(cp.eta, cp.tz))} <small class="font-sans text-xs font-normal text-muted">+${esc(duration(cp.hours_from_departure))}</small></div>
      ${w ? `<div class="text-ink-2">${esc(reason(cp))}</div><table class="mt-1 w-full tabular-nums">${rows}</table>${loadNote}` : ""}
    </div>`;
}

// Markers are plain DOM nodes owned by MapLibre, so their Tailwind classes live here.
// The teardrop is rotated on an inner node: MapLibre positions markers with
// `transform`, and CSS applies `rotate` before it, which would swing the pin
// away from its coordinate.
const PIN = "relative grid size-[26px] place-items-center";
const pinHtml = (letter: string, bg: string) =>
  `<span class="absolute inset-0 -rotate-45 rounded-[50%_50%_50%_0] border-2 border-white ${bg} shadow-[0_2px_6px_rgb(0_0_0/0.3)]"></span>` +
  `<span class="relative font-display text-[13px] font-bold text-white">${letter}</span>`;
const TAG =
  "group flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-[7px] border border-line-2 bg-panel py-[3px] pl-[3px] pr-2 text-xs font-medium shadow-card transition-shadow hover:shadow-float data-[on=true]:z-10 data-[on=true]:border-ink";
const TAG_LETTER =
  "grid size-5 place-items-center rounded-[5px] bg-sand font-display text-sm group-data-[on=true]:bg-ink group-data-[on=true]:text-on-ink";
const TAG_CHIP = "rounded px-1.5 py-px text-[11px] font-semibold not-italic";
const TRUCK =
  "pointer-events-none size-[22px] rounded-md border-[2.5px] border-ink bg-amber shadow-[0_2px_8px_rgb(0_0_0/0.35)] data-[state=arrived]:bg-sign data-[state=stopped]:bg-white";

function makeEl(className: string, html = ""): HTMLDivElement {
  const el = document.createElement("div");
  el.className = className;
  el.innerHTML = html;
  return el;
}

export function MapView(props: Props) {
  const { plan, selectedId, pois, hoveredRouteId, heatmap, showHeatmap, hour, activeCheckpoint, focus, bottomInset, theme } =
    props;
  const lang = useTranslation().i18n.resolvedLanguage; // route tags are text: redraw them in the new language
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  // Bumped every time a basemap style finishes loading. Our sources and layers
  // are re-added then, and every effect below re-pushes its data.
  const [ready, setReady] = useState(0);
  const cb = useRef(props);
  cb.current = props;
  const markers = useRef<maplibregl.Marker[]>([]);
  const truck = useRef<maplibregl.Marker | null>(null);
  const activeFeature = useRef<number | null>(null);

  // Create the map once.
  useEffect(() => {
    if (!container.current) return;
    const map = new maplibregl.Map({
      container: container.current,
      style: STYLE_URL[cb.current.theme],
      // Pakistan and the Gulf, the markets the risk profiles are tuned for.
      center: [58, 27],
      zoom: 3.7,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    // Bottom corners are covered by the forecast dock.
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "top-right");
    mapRef.current = map;

    map.on("style.load", () => {
      map.addSource("heat", { type: "geojson", data: EMPTY });
      map.addSource("routes", { type: "geojson", data: EMPTY });
      map.addSource("segments", { type: "geojson", data: EMPTY });
      map.addSource("checkpoints", { type: "geojson", data: EMPTY });
      map.addSource("stops", { type: "geojson", data: EMPTY });
      map.addSource("closures", { type: "geojson", data: EMPTY });
      map.addSource("pois", { type: "geojson", data: EMPTY });

      // Heat sits under the labels so place names stay readable.
      const firstSymbol = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
      map.addLayer(
        {
          id: "heat",
          type: "circle",
          source: "heat",
          paint: {
            "circle-radius": ["interpolate", ["exponential", 2], ["zoom"], 0, ["get", "r0"], 20, ["*", ["get", "r0"], 1048576]],
            "circle-color": heatColor(0, 48),
            "circle-blur": 1,
            "circle-pitch-alignment": "map",
          },
        },
        firstSymbol,
      );

      map.addLayer({
        id: "route-alt-casing",
        type: "line",
        source: "routes",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#ffffff", "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 9, 7] },
      });
      map.addLayer({
        id: "route-alt",
        type: "line",
        source: "routes",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": ["case", ["boolean", ["feature-state", "hover"], false], "#3a403d", "#8d918a"],
          "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 5, 3.5],
        },
      });
      map.addLayer({
        id: "route-sel-casing",
        type: "line",
        source: "segments",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#1e2321", "line-width": 9 },
      });
      map.addLayer({
        id: "route-sel",
        type: "line",
        source: "segments",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": levelColorExpr, "line-width": 5.5 },
      });
      map.addLayer({
        id: "cp-other",
        type: "circle",
        source: "checkpoints",
        minzoom: 6, // other routes' checkpoints only once zoomed in
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 1.5, 9, 3],
          "circle-color": levelColorExpr,
          "circle-stroke-color": "#fff",
          "circle-stroke-width": 0.8,
          "circle-opacity": 0.85,
        },
      });
      map.addLayer({
        id: "cp",
        type: "circle",
        source: "checkpoints",
        paint: {
          // Zoom must be the outermost input, so the hover case sits inside each stop.
          "circle-radius": [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            ["case", ["boolean", ["feature-state", "active"], false], 8, 4],
            9,
            ["case", ["boolean", ["feature-state", "active"], false], 10, 6.5],
          ],
          "circle-color": levelColorExpr,
          "circle-stroke-color": ["case", ["boolean", ["feature-state", "active"], false], "#1e2321", "#ffffff"],
          "circle-stroke-width": ["case", ["boolean", ["feature-state", "active"], false], 2.5, 1.8],
        },
      });
      // Closures in force: a ring, red when the road is shut, amber for a restriction or incident.
      map.addLayer({
        id: "closures",
        type: "circle",
        source: "closures",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 6, 10, 10],
          "circle-color": "rgba(0,0,0,0)",
          "circle-stroke-width": 3,
          "circle-stroke-color": ["case", ["==", ["get", "closed"], 1], "#c9302c", "#f0a020"],
        },
      });
      // Places along the selected route: fuel only once zoomed in (busy roads have one every few hundred metres).
      const poiColor: ExpressionSpecification = [
        "match",
        ["get", "kind"],
        "fuel",
        STOP_COLORS.fuel,
        "rest_area",
        STOP_COLORS.rest_area,
        STOP_COLORS.weighbridge,
      ];
      const poiPaint = { "circle-color": poiColor, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5 };
      map.addLayer({
        id: "pois-fuel",
        type: "circle",
        source: "pois",
        minzoom: 8,
        filter: ["==", ["get", "kind"], "fuel"],
        paint: { ...poiPaint, "circle-radius": 3.5 },
      });
      map.addLayer({
        id: "pois",
        type: "circle",
        source: "pois",
        filter: ["!=", ["get", "kind"], "fuel"],
        paint: { ...poiPaint, "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 3.5, 10, 5.5] },
      });
      map.addLayer({
        id: "stops",
        type: "circle",
        source: "stops",
        paint: {
          "circle-radius": 6,
          "circle-color": "#ffffff",
          "circle-stroke-color": "#1e2321",
          "circle-stroke-width": 2,
        },
      });
      map.addLayer({
        id: "stops-label",
        type: "symbol",
        source: "stops",
        layout: {
          "text-field": ["get", "label"],
          "text-size": 11,
          "text-offset": [0, 1.2],
          "text-anchor": "top",
          "text-font": ["Noto Sans Regular"],
        },
        paint: { "text-color": "#1e2321", "text-halo-color": "#fff", "text-halo-width": 1.5 },
        minzoom: 6,
      });

      setReady((v) => v + 1);
    });

    {
      const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, maxWidth: "260px" });
      map.on("mousemove", "cp", (e) => {
        const f = e.features?.[0];
        const p = cb.current.plan;
        if (!f || !p) return;
        map.getCanvas().style.cursor = "pointer";
        popup.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number]).setHTML(popupHtml(f, p)).addTo(map);
        cb.current.onHoverCheckpoint(f.properties.idx as number);
      });
      map.on("mouseleave", "cp", () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
        cb.current.onHoverCheckpoint(null);
      });
      map.on("mouseenter", "closures", (e) => {
        const f = e.features?.[0];
        if (!f) return;
        const { name, note } = f.properties as { name: string; note: string };
        popup
          .setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
          .setHTML(
            `<div class="text-[12.5px] leading-snug"><strong class="font-semibold">${esc(name)}</strong>${
              note ? `<div>${esc(note)}</div>` : ""
            }</div>`,
          )
          .addTo(map);
      });
      map.on("mouseleave", "closures", () => popup.remove());
      for (const layer of ["pois", "pois-fuel"]) {
        map.on("mouseenter", layer, (e) => {
          const f = e.features?.[0];
          if (!f) return;
          const { title, detail } = f.properties as { title: string; detail: string };
          popup
            .setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
            .setHTML(
              `<div class="text-[12.5px] leading-snug" dir="${i18n.dir()}"><strong class="font-semibold">${esc(title)}</strong><div>${esc(detail)}</div></div>`,
            )
            .addTo(map);
        });
        map.on("mouseleave", layer, () => popup.remove());
      }
      map.on("click", "route-alt", (e) => {
        const id = e.features?.[0]?.properties.id;
        if (id) cb.current.onSelectRoute(id);
      });
      map.on("mouseenter", "route-alt", () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", "route-alt", () => (map.getCanvas().style.cursor = ""));
    }

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Closures in force now or soon, wherever they are: the planner shows them before and after planning.
  const [closures, setClosures] = useState<MapClosure[]>([]);
  useEffect(() => {
    const ctrl = new AbortController();
    api.closures(ctrl.signal).then(setClosures, () => setClosures([]));
    return () => ctrl.abort();
  }, []);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("closures") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: closures.map((c) => ({
        type: "Feature",
        properties: { closed: c.kind === "closed" ? 1 : 0, name: c.name, note: c.note },
        geometry: { type: "Point", coordinates: [c.lon, c.lat] },
      })),
    });
  }, [closures, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("pois") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: (pois ?? []).map((s) => {
        const kind = i18n.t(`stops.kind.${s.kind}`);
        return {
          type: "Feature",
          properties: {
            kind: s.kind,
            title: s.name || kind,
            detail: [s.name ? kind : "", i18n.t("stops.atKm", { km: km(s.km) })].filter(Boolean).join(" · "),
          },
          geometry: { type: "Point", coordinates: [s.lon, s.lat] },
        };
      }),
    });
  }, [pois, ready, lang]);

  // Theme switch: swap the basemap; "style.load" then rebuilds our layers.
  const appliedTheme = useRef(theme);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || appliedTheme.current === theme) return;
    appliedTheme.current = theme;
    // Until "style.load" fires, the layers don't exist: setFeatureState and
    // friends would throw. Effects all wait on `ready`, so drop it first.
    setReady(0);
    map.setStyle(STYLE_URL[theme], { diff: false });
  }, [theme]);

  // Route lines, labels, origin/destination: whenever a new plan arrives.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    markers.current.forEach((m) => m.remove());
    markers.current = [];
    const routes = plan?.routes ?? [];
    (map.getSource("routes") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: routes.map((r, i) => ({
        type: "Feature",
        id: i,
        properties: { id: r.id },
        geometry: { type: "LineString", coordinates: r.geometry },
      })),
    });
    (map.getSource("checkpoints") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: routes.flatMap((r, ri) =>
        r.checkpoints.map((cp) => ({
          type: "Feature" as const,
          id: ri * 10000 + cp.index,
          properties: { routeId: r.id, idx: cp.index, level: cp.risk?.level ?? -1 },
          geometry: { type: "Point" as const, coordinates: [cp.lon, cp.lat] },
        })),
      ),
    });
    if (!plan || !routes.length) return;

    const first = routes[0].geometry;
    const start = first[0];
    const end = first[first.length - 1];
    markers.current.push(
      new maplibregl.Marker({ element: makeEl(PIN, pinHtml("A", "bg-[#1e2321]")), anchor: "bottom", offset: [0, -5] }).setLngLat(start).addTo(map),
      new maplibregl.Marker({ element: makeEl(PIN, pinHtml("B", "bg-sign")), anchor: "bottom", offset: [0, -5] }).setLngLat(end).addTo(map),
    );

    // Route summary tags placed on each line where routes have split apart.
    routes.forEach((r, i) => {
      const at = pointAlong(r.geometry, [0.5, 0.38, 0.62][i % 3]);
      const kb = r.summary.km_by_level;
      const worst = (["no_travel", "severe", "high"] as const).find((k) => kb[k] >= 0.5);
      const el = makeEl(
        TAG,
        `<b class="${TAG_LETTER}">${esc(r.name.slice(-1))}</b><span>${esc(duration(r.duration_hours))}</span>${
          worst
            ? `<i class="${TAG_CHIP} text-white" style="background:${RISK[worst].color}">${esc(`${km(kb[worst])} ${i18n.t(`risk.${worst}`)}`)}</i>`
            : `<i class="${TAG_CHIP} bg-sign-soft text-sign">${esc(i18n.t("map.lowRisk"))}</i>`
        }`,
      );
      el.dir = i18n.dir();
      el.dataset.id = r.id;
      el.addEventListener("click", () => cb.current.onSelectRoute(r.id));
      markers.current.push(new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(at).addTo(map));
    });

    const b = new maplibregl.LngLatBounds();
    routes.forEach((r) => r.geometry.forEach((c) => b.extend(c)));
    map.fitBounds(b, {
      padding: { top: 64, right: 64, bottom: 64 + bottomInset, left: 64 },
      duration: 900,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan, ready, lang]);

  // Selection: colour the chosen route by risk, grey the rest.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const route = plan?.routes.find((r) => r.id === selectedId);
    (map.getSource("segments") as GeoJSONSource).setData(route?.segments ?? EMPTY);
    (map.getSource("stops") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: (route?.stops ?? []).map((s) => ({
        type: "Feature",
        // Latin-only label: map text in Arabic script needs MapLibre's RTL plugin.
        properties: { label: s.hours >= 1 ? `${Math.round(s.hours)} h` : `${Math.round(s.hours * 60)} min` },
        geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      })),
    });
    const sel = selectedId ?? "";
    map.setFilter("route-alt", ["!=", ["get", "id"], sel]);
    map.setFilter("route-alt-casing", ["!=", ["get", "id"], sel]);
    map.setFilter("cp", ["==", ["get", "routeId"], sel]);
    map.setFilter("cp-other", ["!=", ["get", "routeId"], sel]);
    markers.current.forEach((m) => {
      const el = m.getElement();
      if (el.dataset.id) el.dataset.on = String(el.dataset.id === selectedId);
    });
  }, [plan, selectedId, ready]);

  // Hovering a route card lifts that line on the map.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !plan) return;
    plan.routes.forEach((r, i) => map.setFeatureState({ source: "routes", id: i }, { hover: r.id === hoveredRouteId }));
  }, [hoveredRouteId, plan, ready]);

  // Checkpoint hovered in the list.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !plan) return;
    if (activeFeature.current != null) map.setFeatureState({ source: "checkpoints", id: activeFeature.current }, { active: false });
    const ri = plan.routes.findIndex((r) => r.id === selectedId);
    if (activeCheckpoint == null || ri < 0) {
      activeFeature.current = null;
      return;
    }
    const id = ri * 10000 + activeCheckpoint;
    map.setFeatureState({ source: "checkpoints", id }, { active: true });
    activeFeature.current = id;
  }, [activeCheckpoint, selectedId, plan, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus) return;
    map.easeTo({ center: [focus.lon, focus.lat], zoom: Math.max(map.getZoom(), 7.5), duration: 600 });
  }, [focus]);

  // Heat data: one feature per grid cell with h0..hN intensities.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const src = map.getSource("heat") as GeoJSONSource;
    if (!heatmap) {
      src.setData(EMPTY);
      return;
    }
    // Radius at zoom 0 in px: one grid step (512 px world / 360°), widened so
    // blurred neighbours overlap into a continuous field. Mercator stretches
    // latitude, hence the 1/cos(lat).
    const pxPerDeg = 512 / 360;
    src.setData({
      type: "FeatureCollection",
      features: heatmap.points.map((p) => {
        const props: Record<string, number> = { r0: (heatmap.spacing_deg * pxPerDeg * 1.25) / Math.cos((p.lat * Math.PI) / 180) };
        p.v.forEach((v, i) => (props[`h${i}`] = v));
        return { type: "Feature", properties: props, geometry: { type: "Point", coordinates: [p.lon, p.lat] } };
      }),
    });
  }, [heatmap, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setLayoutProperty("heat", "visibility", showHeatmap ? "visible" : "none");
  }, [showHeatmap, ready]);

  // Slider: recolour the heat field and move the truck. Runs every frame while playing.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    if (heatmap) map.setPaintProperty("heat", "circle-color", heatColor(hour, heatmap.hours));
    const route = plan?.routes.find((r) => r.id === selectedId);
    if (!route) {
      truck.current?.remove();
      truck.current = null;
      return;
    }
    const pos = truckAt(route, hour);
    if (!truck.current) {
      truck.current = new maplibregl.Marker({ element: makeEl(TRUCK, '<span class="mx-auto my-[4.5px] block size-2 rounded-[2px] bg-[#1e2321]"></span>'), anchor: "center" });
      truck.current.setLngLat([pos.lon, pos.lat]).addTo(map);
    }
    truck.current.setLngLat([pos.lon, pos.lat]);
    truck.current.getElement().dataset.state = pos.state;
  }, [hour, heatmap, plan, selectedId, ready]);

  // MapLibre's own (unlayered) CSS sets position: relative on the container,
  // which beats Tailwind's layered utilities; position the wrapper instead.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" />
    </div>
  );
}
