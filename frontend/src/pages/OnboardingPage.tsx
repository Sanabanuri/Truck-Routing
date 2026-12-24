import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { AppShell } from "../components/Chrome";
import { Button, Card, Notice, SelectField, TextField } from "../components/kit";
import { ApiError } from "../lib/api";
import { fleetApi } from "../lib/fleet";
import { REGION_CODES } from "../lib/regions";
import { navigate } from "../lib/router";
import { useSession } from "../lib/useSession";
import type { RegionCode } from "../types";

export function OnboardingPage() {
  const { t } = useTranslation();
  const { refresh, setActive, memberships } = useSession();
  const [name, setName] = useState("");
  const [region, setRegion] = useState<RegionCode>("pk");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const m = await fleetApi.createOrg({ name: name.trim(), region });
      await refresh();
      setActive(m.organization.id);
      navigate("/fleet/vehicles", { replace: true });
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AppShell>
      <main className="mx-auto max-w-lg px-4 py-12">
        <Card className="animate-rise">
          <p className="text-[12px] font-semibold uppercase tracking-[0.08em] text-sign">{t("onboarding.step")}</p>
          <h1 className="mt-1 font-display text-2xl font-bold">
            {memberships.length ? t("onboarding.titleAnother") : t("onboarding.title")}
          </h1>
          <p className="mt-1.5 text-[13.5px] text-muted">{t("onboarding.body")}</p>
          <form onSubmit={submit} className="mt-5 flex flex-col gap-3.5" noValidate>
            {error && !error.fields.name && <Notice tone="error">{error.message}</Notice>}
            <TextField
              label={t("org.name")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t("org.namePlaceholder")}
              maxLength={120}
              error={error?.fields.name}
              required
              autoFocus
            />
            <SelectField
              label={t("org.region")}
              value={region}
              onChange={(e) => setRegion(e.target.value as RegionCode)}
              hint={t("org.regionHint")}
            >
              {REGION_CODES.map((c) => (
                <option key={c} value={c}>
                  {t(`regions.${c}`)}
                </option>
              ))}
            </SelectField>
            <Button type="submit" variant="primary" busy={busy} disabled={!name.trim()} className="h-11 text-[15px]">
              {t("onboarding.create")}
            </Button>
            <p className="text-[12.5px] text-muted">{t("onboarding.invited")}</p>
          </form>
        </Card>
      </main>
    </AppShell>
  );
}
