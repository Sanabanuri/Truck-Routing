import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AppShell } from "../components/Chrome";
import { Button, Card, Notice } from "../components/kit";
import { Spinner } from "../components/ui";
import { ApiError } from "../lib/api";
import { INVITE_KEY } from "../lib/auth";
import { fleetApi } from "../lib/fleet";
import { day } from "../lib/format";
import { Link } from "../lib/Link";
import { navigate } from "../lib/router";
import { useSession } from "../lib/useSession";

function takeToken(): string | null {
  // The token arrives in the URL fragment (never sent to a server). Move it out of
  // the address bar and history at once, into this tab's storage.
  const fromHash = window.location.hash.slice(1);
  try {
    if (fromHash) {
      sessionStorage.setItem(INVITE_KEY, fromHash);
      window.history.replaceState(null, "", window.location.pathname);
    }
    return sessionStorage.getItem(INVITE_KEY);
  } catch {
    return fromHash || null;
  }
}

function forget() {
  try {
    sessionStorage.removeItem(INVITE_KEY);
  } catch {
    /* storage blocked */
  }
}

type Preview = Awaited<ReturnType<typeof fleetApi.previewInvite>>;

export function InvitePage() {
  const { t } = useTranslation();
  const { status, user, refresh, setActive } = useSession();
  const [token] = useState(takeToken);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(token ? null : t("invite.missing"));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    fleetApi.previewInvite(token).then(setPreview, (e: ApiError) => {
      forget();
      setError(e.status === 404 || e.status === 400 ? t("invite.invalid") : e.message);
    });
  }, [token, t]);

  const accept = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const m = await fleetApi.acceptInvite(token);
      forget();
      await refresh();
      setActive(m.organization.id);
      navigate("/fleet", { replace: true });
    } catch (e) {
      setError((e as Error).message);
      if ((e as ApiError).status === 400) forget();
    } finally {
      setBusy(false);
    }
  };

  const wrongAccount = preview && user && user.email.toLowerCase() !== preview.email.toLowerCase();

  return (
    <AppShell>
      <main className="mx-auto max-w-lg px-4 py-12">
        <Card className="animate-rise">
          <h1 className="font-display text-2xl font-bold">{t("invite.title")}</h1>
          {error && (
            <div className="mt-4">
              <Notice tone="error">{error}</Notice>
            </div>
          )}
          {!preview && !error && (
            <div className="mt-6 flex justify-center">
              <Spinner />
            </div>
          )}
          {preview && (
            <div className="mt-3 flex flex-col gap-4">
              <p className="text-[15px] leading-relaxed">
                {t("invite.body", {
                  who: preview.invited_by ?? t("invite.someone"),
                  org: preview.organization,
                  role: t(`roles.${preview.role}.name`),
                })}
              </p>
              <p className="text-[13px] text-muted">{t(`roles.${preview.role}.about`)}</p>
              <p className="text-[12.5px] text-muted">
                {t("invite.forEmail")}{" "}
                <bdi dir="ltr" className="font-semibold text-ink-2">
                  {preview.email}
                </bdi>{" "}
                · {t("invite.expires", { when: day(preview.expires_at) })}
              </p>
              {status === "ready" && !user && (
                <div className="flex flex-wrap gap-2">
                  <Link
                    to="/signup?next=%2Finvite"
                    className="inline-flex h-9 items-center rounded-full bg-accent px-4 text-[14px] font-medium text-white transition hover:bg-accent-hover"
                  >
                    {t("auth.createAccount")}
                  </Link>
                  <Link
                    to="/login?next=%2Finvite"
                    className="inline-flex h-10 items-center rounded-lg border border-line-2 bg-card px-4 font-medium hover:border-ink-2"
                  >
                    {t("auth.signIn")}
                  </Link>
                </div>
              )}
              {wrongAccount && <Notice tone="error">{t("invite.wrongAccount", { email: preview.email })}</Notice>}
              {user && !wrongAccount && (
                <Button variant="primary" busy={busy} onClick={accept} className="self-start">
                  {t("invite.accept", { org: preview.organization })}
                </Button>
              )}
            </div>
          )}
        </Card>
      </main>
    </AppShell>
  );
}
