import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { disable, enable, pushApi, status, type PushStatus } from "../lib/push";
import { Button, Notice } from "./kit";
import { Spinner } from "./ui";

type Busy = "on" | "off" | "test" | null;

/**
 * Turn browser notifications on or off for this device.
 * "settings": a row inside the alert settings. "driver": a card that only shows while
 * there is something the driver can do (turn it on, or install the app first).
 */
export function PushControl({ variant = "settings" }: { variant?: "settings" | "driver" }) {
  const { t } = useTranslation();
  const [push, setPush] = useState<PushStatus>({ state: "loading", device: null });
  const [busy, setBusy] = useState<Busy>(null);
  const [note, setNote] = useState<{ tone: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    let live = true;
    status().then(
      (s) => live && setPush(s),
      () => live && setPush({ state: "unavailable", device: null }),
    );
    return () => {
      live = false;
    };
  }, []);

  const run = async (what: Exclude<Busy, null>) => {
    setBusy(what);
    setNote(null);
    try {
      if (what === "on") setPush(await enable());
      else if (what === "off") {
        await disable(push.device);
        setPush({ state: "off", device: null });
      } else if (push.device) {
        await pushApi.test(push.device.id);
        setNote({ tone: "success", text: t("push.tested") });
      }
    } catch (e) {
      const message = what === "on" ? t("push.failed") : (e as Error).message;
      setNote({ tone: "error", text: message });
      if (what === "test") setPush(await status().catch(() => push)); // a 410 means this device dropped off
    } finally {
      setBusy(null);
    }
  };

  const { state, device } = push;
  const body =
    state === "on" ? t("push.on", { device: device?.device ?? "" }) : state === "loading" ? "" : t(`push.${state}`);

  if (variant === "driver") {
    if (state !== "off" && state !== "install" && state !== "blocked") return null;
    return (
      <div className="rounded-3xl border border-line bg-card px-5 py-4">
        <p className="text-[16px] font-semibold">{t("push.driverTitle")}</p>
        <p className="mt-1 text-[14px] text-muted">{state === "off" ? t("push.driverBody") : body}</p>
        {state === "off" && (
          <Button variant="primary" className="mt-3 h-11 w-full text-[15px]" busy={busy === "on"} onClick={() => run("on")}>
            {t("push.turnOn")}
          </Button>
        )}
        {note && (
          <div className="mt-3">
            <Notice tone={note.tone}>{note.text}</Notice>
          </div>
        )}
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <p className="text-[14px] font-medium text-ink-2">{t("push.title")}</p>
          <p className="mt-0.5 max-w-prose text-[13px] text-muted">{state === "loading" ? <Spinner /> : body}</p>
        </div>
        <div className="flex shrink-0 gap-2">
          {state === "off" && (
            <Button variant="primary" size="sm" busy={busy === "on"} onClick={() => run("on")}>
              {t("push.turnOn")}
            </Button>
          )}
          {state === "on" && (
            <>
              <Button size="sm" busy={busy === "test"} disabled={busy !== null} onClick={() => run("test")}>
                {t("push.test")}
              </Button>
              <Button size="sm" busy={busy === "off"} disabled={busy !== null} onClick={() => run("off")}>
                {t("push.turnOff")}
              </Button>
            </>
          )}
        </div>
      </div>
      {note && (
        <div className="mt-3" role="status">
          <Notice tone={note.tone}>{note.text}</Notice>
        </div>
      )}
    </div>
  );
}
