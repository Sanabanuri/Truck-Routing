import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AppShell } from "../components/Chrome";
import { Badge, Button, Card, Modal, Notice, TextField } from "../components/kit";
import { Spinner } from "../components/ui";
import { ApiError } from "../lib/api";
import { type AuthResult, auth, needsReauth } from "../lib/auth";
import { fleetApi } from "../lib/fleet";
import { day } from "../lib/format";
import { navigate } from "../lib/router";
import { useSession } from "../lib/useSession";

interface Authenticator {
  type: "totp" | "recovery_codes";
  created_at?: number;
  last_used_at?: number | null;
  total_code_count?: number;
  unused_code_count?: number;
}

/** Runs a sensitive allauth call; when the server wants the password again, asks for it and retries. */
function useReauth() {
  const [pending, setPending] = useState<null | (() => Promise<void>)>(null);
  const guarded = useCallback(async (fn: () => Promise<AuthResult>, onOk: (r: AuthResult) => void | Promise<void>) => {
    const r = await fn();
    if (needsReauth(r)) {
      setPending(() => async () => {
        const again = await fn();
        if (!needsReauth(again)) await onOk(again);
      });
      return;
    }
    await onOk(r);
  }, []);
  return { pending, clear: () => setPending(null), guarded };
}

function ReauthDialog({ action, onDone }: { action: (() => Promise<void>) | null; onDone: () => void }) {
  const { t } = useTranslation();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!action) return;
    setBusy(true);
    setError(null);
    try {
      const r = await auth.reauthenticate(password);
      if (r.status === 200) {
        await action();
        setPassword("");
        onDone();
      }
    } catch (err) {
      setError((err as ApiError).fields.password ?? (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={action !== null} title={t("account.confirmTitle")} onClose={onDone}>
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        <p className="text-[13.5px] text-ink-2">{t("account.confirmBody")}</p>
        <TextField
          label={t("auth.password")}
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          error={error ?? undefined}
          dir="ltr"
          autoFocus
        />
        <div className="flex justify-end gap-2">
          <Button onClick={onDone}>{t("common.cancel")}</Button>
          <Button type="submit" variant="primary" busy={busy} disabled={!password}>
            {t("account.confirm")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function Profile() {
  const { t } = useTranslation();
  const { user, refresh } = useSession();
  const [name, setName] = useState(user?.full_name ?? "");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setSaved(false);
    setError(null);
    try {
      await fleetApi.updateMe({ full_name: name });
      await refresh();
      setSaved(true);
    } catch (err) {
      setError((err as ApiError).fields.full_name ?? (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{t("account.profile")}</h2>
      <form onSubmit={submit} className="mt-4 grid gap-3.5 sm:grid-cols-2" noValidate>
        <TextField
          label={t("account.fullName")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={150}
          error={error ?? undefined}
          autoComplete="name"
        />
        <TextField
          label={t("auth.email")}
          value={user?.email ?? ""}
          readOnly
          disabled
          dir="ltr"
          hint={t("account.emailFixed")}
        />
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" variant="primary" busy={busy}>
            {t("common.save")}
          </Button>
          {saved && <span className="text-[13px] text-sign">{t("common.saved")}</span>}
        </div>
      </form>
    </Card>
  );
}

function PasswordCard() {
  const { t } = useTranslation();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setDone(false);
    setFields({});
    setError(null);
    try {
      await auth.changePassword(current, next);
      setCurrent("");
      setNext("");
      setDone(true);
    } catch (err) {
      const apiErr = err as ApiError;
      setFields(apiErr.fields);
      if (!Object.keys(apiErr.fields).length) setError(apiErr.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{t("account.password")}</h2>
      <p className="mt-1 text-[13px] text-muted">{t("account.passwordBody")}</p>
      <form onSubmit={submit} className="mt-4 grid gap-3.5 sm:grid-cols-2" noValidate>
        {error && (
          <div className="sm:col-span-2">
            <Notice tone="error">{error}</Notice>
          </div>
        )}
        <TextField
          label={t("account.currentPassword")}
          type="password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          autoComplete="current-password"
          error={fields.current_password}
          dir="ltr"
        />
        <TextField
          label={t("auth.newPassword")}
          type="password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          autoComplete="new-password"
          error={fields.new_password}
          hint={t("auth.passwordRule")}
          dir="ltr"
        />
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" variant="primary" busy={busy} disabled={!current || !next}>
            {t("account.changePassword")}
          </Button>
          {done && <span className="text-[13px] text-sign">{t("account.passwordChanged")}</span>}
        </div>
      </form>
    </Card>
  );
}

function RecoveryCodes({ codes }: { codes: string[] }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const text = codes.join("\n");
  return (
    <div className="flex flex-col gap-3">
      <Notice>{t("account.recoveryKeep")}</Notice>
      <ol dir="ltr" className="grid grid-cols-2 gap-1.5 rounded-lg bg-sand p-3 font-mono text-[14px] tracking-wider">
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ol>
      <div className="flex gap-2">
        <Button size="sm" onClick={() => navigator.clipboard?.writeText(text).then(() => setCopied(true))}>
          {copied ? t("share.copied") : t("account.copyCodes")}
        </Button>
        <a
          className="inline-flex h-8 items-center rounded-lg border border-line-2 bg-card px-2.5 text-[13px] font-medium hover:border-ink-2"
          href={`data:text/plain;charset=utf-8,${encodeURIComponent(`Lanecast recovery codes\n\n${text}\n`)}`}
          download="lanecast-recovery-codes.txt"
        >
          {t("account.downloadCodes")}
        </a>
      </div>
    </div>
  );
}

function TwoFactorCard() {
  const { t } = useTranslation();
  const { pending, clear, guarded } = useReauth();
  const [list, setList] = useState<Authenticator[] | null>(null);
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const r = await auth.authenticators();
    setList(Array.isArray(r.data) ? (r.data as Authenticator[]) : []);
  }, []);
  useEffect(() => {
    load().catch((e: Error) => setError(e.message));
  }, [load]);

  const totp = list?.find((a) => a.type === "totp");
  const recovery = list?.find((a) => a.type === "recovery_codes");

  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      const err = e as ApiError;
      setError(err.fields.code ?? err.message);
    } finally {
      setBusy(false);
    }
  };

  const startSetup = () =>
    act(async () => {
      const r = await auth.totp();
      const secret = String(r.meta.secret ?? "");
      // A cache-busting query: the QR shows the secret allauth just offered to this session.
      setSetup({ secret, qr: `/api/me/totp-qr.svg?v=${Date.now()}` });
      setCode("");
    });

  const activate = (e: FormEvent) => {
    e.preventDefault();
    void act(() =>
      guarded(
        () => auth.activateTotp(code),
        async () => {
          setSetup(null);
          await load();
          const rc = await auth.recoveryCodes();
          const data = rc.data as { unused_codes?: string[] } | null;
          if (data?.unused_codes) setCodes(data.unused_codes);
        },
      ),
    );
  };

  const showCodes = () =>
    act(() =>
      guarded(auth.recoveryCodes, (r) => {
        const data = r.data as { unused_codes?: string[] } | null;
        setCodes(data?.unused_codes ?? []);
      }),
    );
  const regenerate = () =>
    act(() =>
      guarded(auth.regenerateRecoveryCodes, async () => {
        const r = await auth.recoveryCodes();
        setCodes((r.data as { unused_codes?: string[] } | null)?.unused_codes ?? []);
        await load();
      }),
    );
  const disable = () =>
    act(() =>
      guarded(auth.deactivateTotp, async () => {
        setCodes(null);
        await load();
      }),
    );

  return (
    <Card>
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-display text-lg font-semibold">{t("account.twoFactor")}</h2>
        {list && <Badge tone={totp ? "green" : "neutral"}>{totp ? t("account.on") : t("account.off")}</Badge>}
      </div>
      <p className="mt-1 text-[13px] text-muted">{t("account.twoFactorBody")}</p>
      <div className="mt-4 flex flex-col gap-3.5">
        {error && <Notice tone="error">{error}</Notice>}
        {!list && !error && <Spinner />}
        {list && !totp && !setup && (
          <Button variant="primary" className="self-start" busy={busy} onClick={startSetup}>
            {t("account.enable2fa")}
          </Button>
        )}
        {setup && (
          <form onSubmit={activate} className="grid gap-4 sm:grid-cols-[180px_1fr]">
            <img src={setup.qr} alt={t("account.qrAlt")} width={180} height={180} className="rounded-lg bg-white p-2" />
            <div className="flex flex-col gap-3">
              <ol className="list-decimal space-y-1 ps-5 text-[13.5px] text-ink-2">
                <li>{t("account.step1")}</li>
                <li>{t("account.step2")}</li>
              </ol>
              <details className="text-[12.5px] text-muted">
                <summary className="cursor-pointer">{t("account.manualKey")}</summary>
                <code dir="ltr" className="mt-1 block break-all rounded bg-sand px-2 py-1 font-mono text-ink">
                  {setup.secret}
                </code>
              </details>
              <TextField
                label={t("auth.appCode")}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                inputMode="numeric"
                autoComplete="one-time-code"
                dir="ltr"
              />
              <div className="flex gap-2">
                <Button type="submit" variant="primary" busy={busy} disabled={code.length !== 6}>
                  {t("account.turnOn")}
                </Button>
                <Button onClick={() => setSetup(null)}>{t("common.cancel")}</Button>
              </div>
            </div>
          </form>
        )}
        {totp && (
          <div className="flex flex-col gap-3">
            <p className="text-[13.5px] text-ink-2">
              {t("account.enabledSince", {
                when: totp.created_at ? day(new Date(totp.created_at * 1000)) : "",
              })}
              {recovery?.unused_code_count != null && ` · ${t("account.codesLeft", { n: recovery.unused_code_count })}`}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" busy={busy} onClick={showCodes}>
                {t("account.viewCodes")}
              </Button>
              <Button size="sm" busy={busy} onClick={regenerate}>
                {t("account.newCodes")}
              </Button>
              <Button size="sm" variant="ghost" className="text-danger" busy={busy} onClick={disable}>
                {t("account.disable2fa")}
              </Button>
            </div>
          </div>
        )}
        {codes && codes.length > 0 && <RecoveryCodes codes={codes} />}
      </div>
      <ReauthDialog action={pending} onDone={clear} />
    </Card>
  );
}

export function AccountPage() {
  const { t } = useTranslation();
  const { status, user } = useSession();
  useEffect(() => {
    if (status === "ready" && !user) navigate("/login?next=%2Faccount", { replace: true });
  }, [status, user]);
  if (!user) return null;
  return (
    <AppShell>
      <main className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-8 md:px-6">
        <div>
          <h1 className="font-display text-[26px] font-bold">{t("account.title")}</h1>
          <p className="mt-1 text-[13.5px] text-muted">{t("account.subtitle")}</p>
        </div>
        <Profile />
        <PasswordCard />
        <TwoFactorCard />
      </main>
    </AppShell>
  );
}
