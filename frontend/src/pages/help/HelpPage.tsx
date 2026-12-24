/** Help: short answers to what dispatchers, owners and drivers ask, with a filter. Works signed in or out. */
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { AppShell } from "../../components/Chrome";
import { ARTICLES, type Article } from "./content";

function matches(a: Article, q: string) {
  const text = `${a.title} ${a.body.join(" ")}`.toLocaleLowerCase();
  return q.split(/\s+/).every((w) => text.includes(w));
}

export function HelpPage() {
  const { t, i18n } = useTranslation();
  const lang = (i18n.resolvedLanguage ?? "en") as keyof typeof ARTICLES;
  const articles = ARTICLES[lang] ?? ARTICLES.en;
  const [query, setQuery] = useState("");
  const q = query.trim().toLocaleLowerCase();
  const shown = useMemo(() => (q ? articles.filter((a) => matches(a, q)) : articles), [articles, q]);

  return (
    <AppShell>
      <main className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-8 md:px-6">
        <div>
          <h1 className="font-display text-[26px] font-bold">{t("help.title")}</h1>
          <p className="mt-1 text-[13.5px] text-muted">{t("help.subtitle")}</p>
        </div>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("help.search")}
          aria-label={t("help.search")}
          className="h-11 w-full rounded-xl border border-line-2 bg-card px-4 text-[15px] outline-none transition placeholder:text-muted focus:border-accent focus:ring-4 focus:ring-accent/15"
        />
        {!q && (
          <nav aria-label={t("help.contents")} className="flex flex-wrap gap-2">
            {articles.map((a) => (
              <a
                key={a.id}
                href={`#${a.id}`}
                className="rounded-full border border-line bg-card px-3 py-1 text-[13px] text-ink-2 transition hover:border-line-2 hover:text-ink"
              >
                {a.title}
              </a>
            ))}
          </nav>
        )}
        {shown.length === 0 ? (
          <p className="rounded-2xl border border-line bg-card px-5 py-8 text-center text-[14px] text-muted">
            {t("help.nothing")}
          </p>
        ) : (
          <div className="overflow-hidden rounded-2xl border border-line bg-card [&>article+article]:border-t [&>article+article]:border-line">
            {shown.map((a) => (
              <article key={a.id} id={a.id} className="scroll-mt-20 px-5 py-5 md:px-6">
                <h2 className="text-[17px] font-semibold">{a.title}</h2>
                {a.body.map((p, i) => (
                  <p key={i} className="mt-2 max-w-[68ch] text-[14.5px] leading-relaxed text-ink-2">
                    {p}
                  </p>
                ))}
                {a.code && (
                  <pre
                    dir="ltr"
                    className="mt-3 overflow-x-auto rounded-xl bg-sand px-4 py-3 text-start font-mono text-[12px] leading-relaxed text-ink-2"
                  >
                    {a.code}
                  </pre>
                )}
              </article>
            ))}
          </div>
        )}
        <p className="text-[13px] text-muted">{t("help.more")}</p>
      </main>
    </AppShell>
  );
}
