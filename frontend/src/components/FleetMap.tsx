/**
 * The fleet at a glance: one dot per active trip, placed where the worst weather ahead
 * of it is (or at its origin before it has been checked), coloured by that risk, with a
 * faint line to its destination. Road closures in force, and drivers' reports, are rings: red when the road is shut.
 */
import maplibregl, { type GeoJSONSource } from "maplibre-gl";
// See MapView: the plugin shapes Arabic and Urdu labels; it loads only when needed.
import rtlTextPluginUrl from "../../node_modules/@mapbox/mapbox-gl-rtl-text/dist/mapbox-gl-rtl-text.js?url";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { levelKey } from "../lib/alerts";
import type { MapPin } from "../lib/fleet";
import { esc, levelColor, shortPlace } from "../lib/format";
import type { MapClosure } from "../types";

if (maplibregl.getRTLTextPluginStatus() === "unavailable") {
  maplibregl.setRTLTextPlugin(rtlTextPluginUrl, true).catch((e: unknown) => console.warn("RTL text plugin failed", e));
}

const STYLE_URL = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};

function currentTheme(): "light" | "dark" {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function pinsGeoJSON(pins: MapPin[]) {
  const lanes: GeoJSON.Feature[] = [];
  const dots: GeoJSON.Feature[] = [];
  for (const p of pins) {
    const at = p.watch ?? p.origin;
    const color = levelColor(p.level);
    lanes.push({
      type: "Feature",
      properties: { color },
      geometry: { type: "LineString", coordinates: [at, p.destination] },
    });
    dots.push({
      type: "Feature",
      properties: { id: p.id, color, onRoad: p.status === "in_progress" ? 1 : 0 },
      geometry: { type: "Point", coordinates: at },
    });
  }
  return {
    lanes: { type: "FeatureCollection", features: lanes } as GeoJSON.FeatureCollection,
    dots: { type: "FeatureCollection", features: dots } as GeoJSON.FeatureCollection,
  };
}

function closuresGeoJSON(closures: MapClosure[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: closures.map((c) => ({
      type: "Feature",
      properties: { id: c.id, closed: c.kind === "closed" ? 1 : 0 },
      geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    })),
  };
}

export function FleetMap({
  pins,
  closures,
  onOpen,
}: {
  pins: MapPin[];
  closures: MapClosure[];
  onOpen: (pin: MapPin) => void;
}) {
  const { t } = useTranslation();
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const data = useRef({ pins, closures, onOpen, t });
  data.current = { pins, closures, onOpen, t };

  useEffect(() => {
    if (!container.current) return;
    const map = new maplibregl.Map({
      container: container.current,
      style: STYLE_URL[currentTheme()],
      center: [62, 28],
      zoom: 3.6,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
      cooperativeGestures: true, // the page scrolls over the map; two fingers / ctrl to zoom it
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    mapRef.current = map;
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });

    const draw = () => {
      const { lanes, dots } = pinsGeoJSON(data.current.pins);
      (map.getSource("lanes") as GeoJSONSource | undefined)?.setData(lanes);
      (map.getSource("dots") as GeoJSONSource | undefined)?.setData(dots);
      (map.getSource("closures") as GeoJSONSource | undefined)?.setData(closuresGeoJSON(data.current.closures));
    };

    map.on("style.load", () => {
      map.addSource("lanes", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("dots", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("closures", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({
        id: "lanes",
        type: "line",
        source: "lanes",
        paint: { "line-color": ["get", "color"], "line-width": 1.5, "line-opacity": 0.45, "line-dasharray": [2, 2] },
      });
      map.addLayer({
        id: "closures",
        type: "circle",
        source: "closures",
        paint: {
          "circle-radius": 7,
          "circle-color": "rgba(0,0,0,0)",
          "circle-stroke-width": 3,
          "circle-stroke-color": ["case", ["==", ["get", "closed"], 1], "#c9302c", "#f0a020"],
        },
      });
      map.addLayer({
        id: "dots",
        type: "circle",
        source: "dots",
        paint: {
          "circle-radius": ["case", ["==", ["get", "onRoad"], 1], 7, 5.5],
          "circle-color": ["get", "color"],
          "circle-stroke-width": 2,
          "circle-stroke-color": currentTheme() === "dark" ? "#1c1c1e" : "#ffffff",
        },
      });
      draw();
    });

    map.on("mouseenter", "dots", (e) => {
      map.getCanvas().style.cursor = "pointer";
      const id = e.features?.[0]?.properties?.id;
      const pin = data.current.pins.find((p) => p.id === id);
      if (!pin) return;
      const { t } = data.current;
      const risk = pin.level == null ? t("overview.unchecked") : t(`risk.${levelKey(pin.level)}`);
      popup
        .setLngLat(pin.watch ?? pin.origin)
        .setHTML(
          `<div class="text-[12.5px] leading-snug"><strong class="font-semibold">${esc(shortPlace(pin.origin_label))} → ${esc(
            shortPlace(pin.destination_label),
          )}</strong>${pin.reference ? `<div class="text-muted">${esc(pin.reference)}</div>` : ""}<div>${esc(
            risk,
          )}</div></div>`,
        )
        .addTo(map);
    });
    map.on("mouseenter", "closures", (e) => {
      const id = e.features?.[0]?.properties?.id;
      const c = data.current.closures.find((x) => x.id === id);
      if (!c) return;
      map.getCanvas().style.cursor = "default";
      popup
        .setLngLat([c.lon, c.lat])
        .setHTML(
          `<div class="text-[12.5px] leading-snug"><strong class="font-semibold">${esc(c.name)}</strong>${
            c.note ? `<div class="text-muted">${esc(c.note)}</div>` : ""
          }</div>`,
        )
        .addTo(map);
    });
    map.on("mouseleave", "closures", () => {
      map.getCanvas().style.cursor = "";
      popup.remove();
    });
    map.on("mouseleave", "dots", () => {
      map.getCanvas().style.cursor = "";
      popup.remove();
    });
    map.on("click", "dots", (e) => {
      const id = e.features?.[0]?.properties?.id;
      const pin = data.current.pins.find((p) => p.id === id);
      if (pin) data.current.onOpen(pin);
    });

    // Follow the app's light/dark switch.
    const observer = new MutationObserver(() => map.setStyle(STYLE_URL[currentTheme()]));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      observer.disconnect();
      popup.remove();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // New data: redraw, and frame the trips the first time there are any.
  const framed = useRef(false);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const apply = () => {
      const { lanes, dots } = pinsGeoJSON(pins);
      (map.getSource("lanes") as GeoJSONSource | undefined)?.setData(lanes);
      (map.getSource("dots") as GeoJSONSource | undefined)?.setData(dots);
      (map.getSource("closures") as GeoJSONSource | undefined)?.setData(closuresGeoJSON(closures));
      if (!framed.current && pins.length > 0) {
        framed.current = true;
        const bounds = new maplibregl.LngLatBounds();
        for (const p of pins) {
          bounds.extend(p.watch ?? p.origin);
          bounds.extend(p.destination);
        }
        map.fitBounds(bounds, { padding: 48, maxZoom: 7, duration: 0 });
      }
    };
    if (map.isStyleLoaded()) apply();
    else map.once("idle", apply);
  }, [pins, closures]);

  return <div ref={container} className="h-full w-full" role="region" aria-label={t("overview.map")} />;
}
