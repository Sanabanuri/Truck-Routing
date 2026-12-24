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
              className="inline-flex h-9 items-center rounded-full bg-accent px-4 text-[14px] font-medium text-white transition hover:bg-accent-hover"
            >
              {t("nav.planner")}
            </Link>
          }
        />
      </main>
    </AppShell>
  );
}
