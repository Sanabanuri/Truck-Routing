import { createContext, useContext } from "react";
import type { MembershipSummary, Perm, User } from "./fleet";

export interface SessionValue {
  status: "loading" | "ready" | "offline";
  user: User | null;
  memberships: MembershipSummary[];
  /** The organization the fleet pages work on. */
  active: MembershipSummary | null;
  setActive: (orgId: string) => void;
  can: (perm: Perm) => boolean;
  refresh: () => Promise<void>;
}

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside <SessionProvider>");
  return ctx;
}
