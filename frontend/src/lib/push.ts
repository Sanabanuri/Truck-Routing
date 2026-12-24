/**
 * Browser push notifications for trip alerts.
 *
 * The server holds one subscription per browser (see backend alerts/push.py). This
 * module asks the person for permission, subscribes this browser with the server's
 * public key, and keeps the server's copy fresh: browsers can rotate their keys, so
 * every visit re-sends the current subscription.
 */
import i18n from "../i18n";
import { request, json } from "./api";

export interface PushDevice {
  id: number;
  device: string;
  language: "en" | "ur" | "ar";
  created_at: string;
  last_sent_at: string | null;
}

interface PushConfig {
  enabled: boolean;
  public_key: string;
}

/** Where this browser stands, in the order a person would hit the obstacles. */
export type PushState =
  | "loading"
  | "unsupported" // no service workers or Push API
  | "install" // iPhone/iPad: push works only in the app added to the Home Screen
  | "unavailable" // the server has no push key
  | "blocked" // the person said no; only the browser's site settings can undo it
  | "off"
  | "on";

export const pushApi = {
  config: () => request<PushConfig>("push/config"),
  devices: () => request<PushDevice[]>("push/subscriptions"),
  remove: (id: number) => request<void>(`push/subscriptions/${id}`, { method: "DELETE" }),
  test: (id: number) => request<void>(`push/subscriptions/${id}/test`, { method: "POST" }),
  save: (sub: PushSubscription) =>
    request<PushDevice>("push/subscriptions", {
      method: "POST",
      body: json({ ...sub.toJSON(), language: language() }),
    }),
};

function language(): "en" | "ur" | "ar" {
  const lang = i18n.resolvedLanguage;
  return lang === "ur" || lang === "ar" ? lang : "en";
}

export function supported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

function appleMobile(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

function installed(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
}

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

function sameKey(sub: PushSubscription, publicKey: string): boolean {
  const current = sub.options.applicationServerKey;
  if (!current) return false;
  const a = new Uint8Array(current);
  const b = keyBytes(publicKey);
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

/** The service worker that receives pushes. Registered on demand, so development gets it too. */
async function worker(): Promise<ServiceWorkerRegistration> {
  await navigator.serviceWorker.register("/sw.js");
  return navigator.serviceWorker.ready;
}

export interface PushStatus {
  state: PushState;
  device: PushDevice | null; // this browser, as the server knows it
}

/** Read this browser's state; when it is subscribed, refresh the server's copy and return it. */
export async function status(): Promise<PushStatus> {
  if (!supported()) return { state: appleMobile() && !installed() ? "install" : "unsupported", device: null };
  const config = await pushApi.config();
  if (!config.enabled) return { state: "unavailable", device: null };
  if (Notification.permission === "denied") return { state: "blocked", device: null };
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (!sub || Notification.permission !== "granted") return { state: "off", device: null };
  if (!sameKey(sub, config.public_key)) {
    await sub.unsubscribe(); // the server's key changed: the old subscription can't be used
    return { state: "off", device: null };
  }
  return { state: "on", device: await pushApi.save(sub) };
}

/** Ask for permission and subscribe this browser. Must run from a click: browsers require it. */
export async function enable(): Promise<PushStatus> {
  const config = await pushApi.config();
  if (!config.enabled) return { state: "unavailable", device: null };
  const permission = await Notification.requestPermission();
  if (permission === "denied") return { state: "blocked", device: null };
  if (permission !== "granted") return { state: "off", device: null };
  const reg = await worker();
  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub, config.public_key)) {
    await sub.unsubscribe();
    sub = null;
  }
  sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(config.public_key) });
  return { state: "on", device: await pushApi.save(sub) };
}

/** Stop notifications on this browser, here and on the server. */
export async function disable(device: PushDevice | null): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (device) await pushApi.remove(device.id).catch(() => undefined); // already gone is fine
  await sub?.unsubscribe();
}
