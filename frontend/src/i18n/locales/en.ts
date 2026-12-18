/** English (source language). Urdu and Arabic must provide every key: see `Messages`. */
export const en = {
  brand: {
    tagline: "Weather-aware routing for heavy trucks",
  },
  language: {
    label: "Language",
  },
  theme: {
    toLight: "Switch to light theme",
    toDark: "Switch to dark theme",
    light: "Light theme",
    dark: "Dark theme",
  },
  share: {
    button: "Share",
    copied: "Copied",
    title: "Copy a link to this trip",
  },
  trip: {
    edit: "Edit trip",
    summary: "{{when}} · {{load}} lb · every {{interval}} mi",
  },
  recommendation: {
    take: "Take {{name}}",
    hold: "Hold the load",
  },
  checkpoints: {
    heading: "{{name}} checkpoints",
    count: "{{n}} weather checks · every {{interval}} mi",
  },
  legend: {
    label: "Risk legend",
  },
  risk: {
    low: "Low",
    moderate: "Moderate",
    high: "High",
    severe: "Severe",
    no_travel: "No Travel",
  },
  empty: {
    title: "Plan a trip to compare three routes",
    body: "Each checkpoint uses the forecast for the hour your truck reaches it.",
  },
  footer: {
    credits: "Routing: Valhalla / OSRM · Weather: Open-Meteo · Places: Photon / OSM · Map: OpenFreeMap",
  },
  errors: {
    unexpected: "Something went wrong. Please reload the page.",
    reload: "Reload",
  },
};

type Strings<T> = { [K in keyof T]: T[K] extends string ? string : Strings<T[K]> };

/** The shape every language must match. A missing key is a type error. */
export type Messages = Strings<typeof en>;
