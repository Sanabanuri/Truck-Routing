import { useCallback, useEffect, useRef, useState } from "react";
import { useSession } from "../../lib/useSession";

/** Loads data for the active organization; reloads when it, or `key` (e.g. a filter), changes. */
export function useOrgData<T>(load: (orgId: string, signal: AbortSignal) => Promise<T>, key = "") {
  const { active } = useSession();
  const orgId = active?.organization.id;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const loader = useRef(load);
  loader.current = load;

  const shownOrg = useRef(orgId);

  useEffect(() => {
    if (!orgId) return;
    if (shownOrg.current !== orgId) {
      // Never show one organization's rows under another's name, even for a moment.
      shownOrg.current = orgId;
      setData(null);
    }
    const ctrl = new AbortController();
    setError(null);
    loader.current(orgId, ctrl.signal).then(
      (d) => !ctrl.signal.aborted && setData(d),
      (e: Error) => {
        if (e.name !== "AbortError" && !ctrl.signal.aborted) setError(e.message);
      },
    );
    return () => ctrl.abort();
  }, [orgId, version, key]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload, setData, orgId: orgId ?? "" };
}
