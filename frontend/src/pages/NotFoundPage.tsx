import { useTranslation } from "react-i18next";
import { AppShell } from "../components/Chrome";
import { EmptyState } from "../components/kit";
import { Link } from "../lib/Link";

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <AppShell>
      <main className="mx-auto max-w-lg px-4 py-16">
        <EmptyState
          title={t("notFound.title")}
          body={t("notFound.body")}
          action={
            <Link
              to="/"
              className="inline-flex h-10 items-center rounded-lg bg-ink px-4 font-semibold text-on-ink hover:opacity-90"
            >
              {t("nav.planner")}
            </Link>
          }
        />
      </main>
    </AppShell>
  );
}
