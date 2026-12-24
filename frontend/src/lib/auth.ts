/**
 * allauth's headless API (browser client): sign-up, login, email codes, 2FA,
 * password reset and re-authentication. Sessions are HttpOnly cookies, so no
 * token ever touches JavaScript.
 *
 * 401 is not an error here: it says which step of a flow is pending.
 */
import i18n from "../i18n";
import { ApiError, csrfToken } from "./api";

const BASE = `${(import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "")}/api/auth/browser/v1`;

export type FlowId =
  | "login"
  | "signup"
  | "verify_email"
  | "mfa_authenticate"
  | "password_reset_by_code"
  | "reauthenticate"
  | "mfa_reauthenticate";

export interface AuthResult {
  status: number;
  authenticated: boolean;
  /** The step the user must complete next, if any. */
  pending: FlowId | null;
  /** Ways to re-authenticate when `status` is 401 on a signed-in session. */
  flows: FlowId[];
  /** Endpoint-specific payload (an object, or a list for authenticators). */
  data: unknown;
  meta: Record<string, unknown>;
}

interface Raw {
  status?: number;
  data?: { flows?: Array<{ id: FlowId; is_pending?: boolean }> } | unknown[];
  meta?: { is_authenticated?: boolean } & Record<string, unknown>;
  errors?: Array<{ message: string; code: string; param?: string }>;
}

async function call(path: string, method = "GET", body?: unknown): Promise<AuthResult> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const token = csrfToken();
    if (token) headers["X-CSRFToken"] = token;
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}/${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(i18n.t("errors.offline"));
  }
  const raw: Raw = await res.json().catch(() => ({}));
  if (res.status === 200 || res.status === 401 || (res.status === 404 && raw.meta)) {
    const flows = (!Array.isArray(raw.data) && raw.data?.flows) || [];
    return {
      status: res.status,
      authenticated: Boolean(raw.meta?.is_authenticated) && res.status === 200,
      pending: flows.find((f) => f.is_pending)?.id ?? null,
      flows: flows.map((f) => f.id),
      data: raw.data ?? null,
      meta: raw.meta ?? {},
    };
  }
  if (res.status === 410) {
    return { status: 410, authenticated: false, pending: null, flows: [], data: null, meta: {} };
  }
  const errors = raw.errors ?? [];
  const fields: Record<string, string> = {};
  for (const e of errors) if (e.param && !fields[e.param]) fields[e.param] = authMessage(e.code, e.message);
  const first = errors[0];
  const message =
    res.status === 429
      ? i18n.t("errors.tooMany")
      : res.status === 409
        ? i18n.t("auth.errors.conflict")
        : first
          ? authMessage(first.code, first.message)
          : i18n.t("errors.generic");
  throw new ApiError(message, res.status, fields);
}

/** allauth error codes we phrase ourselves (in the user's language); others keep the server's text. */
const KNOWN_CODES = new Set([
  "email_password_mismatch",
  "too_many_login_attempts",
  "incorrect_code",
  "invalid_or_expired_key",
  "same_as_current",
  "email_taken",
  "password_too_short",
  "password_too_common",
  "password_entirely_numeric",
  "password_too_similar",
  "incorrect_password",
  "enter_current_password",
  "unknown_email",
]);

function authMessage(code: string, fallback: string): string {
  return KNOWN_CODES.has(code) ? i18n.t(`auth.errors.${code}`) : fallback;
}

export const auth = {
  session: () => call("auth/session"),
  login: (email: string, password: string) => call("auth/login", "POST", { email, password }),
  signup: (email: string, password: string) => call("auth/signup", "POST", { email, password }),
  verifyEmail: (key: string) => call("auth/email/verify", "POST", { key }),
  resendVerification: () => call("auth/email/verify/resend", "POST"),
  twoFactor: (code: string) => call("auth/2fa/authenticate", "POST", { code }),
  requestReset: (email: string) => call("auth/password/request", "POST", { email }),
  resetPassword: (key: string, password: string) => call("auth/password/reset", "POST", { key, password }),
  logout: () => call("auth/session", "DELETE"),
  reauthenticate: (password: string) => call("auth/reauthenticate", "POST", { password }),
  reauthenticate2fa: (code: string) => call("auth/2fa/reauthenticate", "POST", { code }),
  changePassword: (current_password: string, new_password: string) =>
    call("account/password/change", "POST", { current_password, new_password }),
  authenticators: () => call("account/authenticators"),
  totp: () => call("account/authenticators/totp"),
  activateTotp: (code: string) => call("account/authenticators/totp", "POST", { code }),
  deactivateTotp: () => call("account/authenticators/totp", "DELETE"),
  recoveryCodes: () => call("account/authenticators/recovery-codes"),
  regenerateRecoveryCodes: () => call("account/authenticators/recovery-codes", "POST"),
};

/** True when the server wants the password (or a 2FA code) again before a sensitive change. */
export function needsReauth(r: AuthResult): boolean {
  return r.status === 401 && r.authenticated === false && r.meta.is_authenticated === true;
}

/** Only same-site paths: never let a ?next= value send someone to another origin. */
export function safeNext(raw: string | null | undefined, fallback = "/fleet"): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return fallback;
  return raw;
}

/** sessionStorage key: an invitation token waits here (this tab only) while the person signs in or signs up. */
export const INVITE_KEY = "invite";
