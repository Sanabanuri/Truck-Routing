import type { Route } from "../types";

/** Where the truck is `hours` after departure (clamped to the trip). */
export function truckAt(route: Route, hours: number): { lon: number; lat: number; state: "driving" | "stopped" | "arrived" } {
  const t = route.track;
  if (hours <= t[0][0]) return { lon: t[0][1], lat: t[0][2], state: "driving" };
  const last = t[t.length - 1];
  if (hours >= last[0]) return { lon: last[1], lat: last[2], state: "arrived" };
  let lo = 0;
  let hi = t.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (t[mid][0] <= hours) lo = mid;
    else hi = mid;
  }
  const a = t[lo];
  const b = t[hi];
  const span = b[0] - a[0];
  const f = span === 0 ? 0 : (hours - a[0]) / span;
  const stopped = a[1] === b[1] && a[2] === b[2];
  return { lon: a[1] + (b[1] - a[1]) * f, lat: a[2] + (b[2] - a[2]) * f, state: stopped ? "stopped" : "driving" };
}

export function pointAlong(coords: [number, number][], fraction: number): [number, number] {
  let total = 0;
  const lens: number[] = [];
  for (let i = 1; i < coords.length; i++) {
    const d = Math.hypot(coords[i][0] - coords[i - 1][0], coords[i][1] - coords[i - 1][1]);
    lens.push(d);
    total += d;
  }
  let target = total * fraction;
  for (let i = 0; i < lens.length; i++) {
    if (target <= lens[i]) {
      const f = lens[i] === 0 ? 0 : target / lens[i];
      return [coords[i][0] + (coords[i + 1][0] - coords[i][0]) * f, coords[i][1] + (coords[i + 1][1] - coords[i][1]) * f];
    }
    target -= lens[i];
  }
  return coords[coords.length - 1];
}
