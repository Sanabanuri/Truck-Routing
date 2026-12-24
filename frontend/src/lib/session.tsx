import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { fleetApi, type MembershipSummary, type User } from "./fleet";
import { SessionContext, type SessionValue } from "./useSession";

const ORG_KEY = "org";

function storedOrg(): string | null {
  try {
    return localStorage.getItem(ORG_KEY);
  } catch {
    return null;
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SessionValue["status"]>("loading");
  const [user, setUser] = useState<User | null>(null);
  const [memberships, setMemberships] = useState<MembershipSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(storedOrg);

  const refresh = useCallback(async () => {
    try {
      const me = await fleetApi.me();
      setUser(me.user);
      setMemberships(me.memberships);
      setStatus("ready");
    } catch {
      setStatus((s) => (s === "loading" ? "offline" : s));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const setActive = useCallback((orgId: string) => {
    setActiveId(orgId);
    try {
      localStorage.setItem(ORG_KEY, orgId);
    } catch {
      /* private mode */
    }
  }, []);

  const value = useMemo<SessionValue>(() => {
    // A stored id that is no longer ours (left, removed, another account) falls back to the first.
    const active = memberships.find((m) => m.organization.id === activeId) ?? memberships[0] ?? null;
    return {
      status,
      user,
      memberships,
      active,
      setActive,
      can: (perm) => Boolean(active?.permissions.includes(perm)),
      has: (feature) => Boolean(active?.features.includes(feature)),
      refresh,
    };
  }, [status, user, memberships, activeId, setActive, refresh]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
