import { useEffect, useState } from "react";
import type { RegionCode, RegionProfile } from "../types";
import { api } from "./api";

export const REGION_CODES: RegionCode[] = ["pk", "ae", "sa", "intl"];

export function isRegionCode(v: unknown): v is RegionCode {
  return typeof v === "string" && (REGION_CODES as string[]).includes(v);
}

// Profiles change only with a deploy: fetch once per page load and share.
let pending: Promise<RegionProfile[]> | null = null;

function loadProfiles(): Promise<RegionProfile[]> {
  pending ??= api.regions().then(
    (r) => r.profiles,
    (err) => {
      pending = null; // let a later render retry
      throw err;
    },
  );
  return pending;
}

/** All region profiles, or null while loading (or if the server can't be reached). */
export function useRegionProfiles(): RegionProfile[] | null {
  const [profiles, setProfiles] = useState<RegionProfile[] | null>(null);
  useEffect(() => {
    let live = true;
    loadProfiles().then(
      (p) => live && setProfiles(p),
      () => undefined, // non-essential: the form still works with defaults
    );
    return () => {
      live = false;
    };
  }, []);
  return profiles;
}
