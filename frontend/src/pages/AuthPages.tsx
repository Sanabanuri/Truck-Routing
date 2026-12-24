/** Sign in, create account, email code, 2FA code and password reset. */
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Notice, TextField } from "../components/kit";
import { Brand, ThemeButton } from "../components/Chrome";
import { LanguageSwitcher } from "../components/LanguageSwitcher";
import { ApiError } from "../lib/api";
import { type AuthResult, INVITE_KEY, auth, safeNext } from "../lib/auth";
import { Link } from "../lib/Link";
import { navigate, useSearch } from "../lib/router";
import { useSession } from "../lib/useSession";
import { useTheme } from "../lib/theme";

function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const [theme, toggleTheme] = useTheme();
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr] bg-paper font-sans text-sm text-ink antialiased">
      <header className="flex items-center justify-between px-5 py-4 md:px-8">
        <Brand />
        <div className="flex items-center gap-2">
          <LanguageSwitcher />
          <ThemeButton theme={theme} onToggle={toggleTheme} />
        </div>
      </header>
      <main className="flex items-start justify-center px-4 pb-16 pt-6 md:pt-14">
        <div className="w-full max-w-[400px] animate-rise">
          <div className="rounded-2xl border border-line bg-panel p-6 shadow-card md:p-7">
            <h1 className="font-display text-[24px] font-bold leading-tight">{title}</h1>
            {subtitle && <p className="mt-1.5 text-[13.5px] text-muted">{subtitle}</p>}
            <div className="mt-5">{children}</div>
          </div>
          {footer && <div className="mt-4 text-center text-[13.5px] text-ink-2">{footer}</div>}
        </div>
      </main>
    </div>
  );
}

function useNext(): string {
  const search = useSearch();
  return safeNext(new URLSearchParams(search).get("next"));
}

/**
 * `server=1`: `next` is a page the server renders (the staff admin), not one of the app's
 * own, so the sign-in ends with a full page load instead of an in-app navigation.
 */
const fromServer = () => new URLSearchParams(window.location.search).get("server") === "1";

const withNext = (path: string, next: string) => {
  if (next === "/fleet") return path;
  const q = new URLSearchParams({ next });
  if (fromServer()) q.set("server", "1");
  return `${path}?${q}`;
};

/** Where a finished sign-in lands: a pending invitation first, else `next`. */
function useFinish() {
  const { refresh } = useSession();
  return async (r: AuthResult, next: string) => {
    if (r.authenticated) {
      if (fromServer()) {
        window.location.assign(next); // same-site path: `next` went through safeNext
        return;
      }
      await refresh();
      let invite: string | null = null;
      try {
        invite = sessionStorage.getItem(INVITE_KEY);
      } catch {
        /* storage blocked */
      }
      navigate(invite ? "/invite" : next, { replace: true });
    } else if (r.pending === "verify_email") navigate(withNext("/verify-email", next));
    else if (r.pending === "mfa_authenticate") navigate(withNext("/login/2fa", next));
  };
}

function useForm() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setFields({});
    try {
      await fn();
    } catch (e) {
      const err = e as ApiError;
      setFields(err.fields ?? {});
      if (!err.fields || Object.keys(err.fields).length === 0) setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, fields, run, setError };
}

function PasswordField({
  label,
  value,
  onChange,
  error,
  autoComplete,
  hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  error?: string;
  autoComplete: "current-password" | "new-password";
  hint?: string;
}) {
  const { t } = useTranslation();
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <TextField
        label={label}
        type={shown ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        error={error}
        hint={hint}
        required
        dir="ltr"
        className="[&_input]:pe-16"
      />
      <button
        type="button"
        onClick={() => setShown((s) => !s)}
        className="absolute end-2 top-[30px] rounded-md px-2 py-1 text-[12px] font-semibold text-ink-2 hover:bg-hover"
        aria-pressed={shown}
      >
        {shown ? t("auth.hide") : t("auth.show")}
      </button>
    </div>
  );
}

const linkCls = "font-medium text-accent hover:underline";

export function LoginPage() {
  const { t } = useTranslation();
  const next = useNext();
  const finish = useFinish();
  const search = useSearch();
  const { busy, error, fields, run } = useForm();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const reset = new URLSearchParams(search).get("reset") === "1";

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => finish(await auth.login(email.trim(), password), next));
  };

  return (
    <AuthLayout
      title={t("auth.signInTitle")}
      subtitle={t("auth.signInSubtitle")}
      footer={
        <>
          {t("auth.noAccount")}{" "}
          <Link to={withNext("/signup", next)} className={linkCls}>
            {t("auth.createAccount")}
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        {reset && <Notice tone="success">{t("auth.resetDone")}</Notice>}
        {error && <Notice tone="error">{error}</Notice>}
        <TextField
          label={t("auth.email")}
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="username"
          error={fields.email}
          required
          dir="ltr"
          autoFocus
        />
        <PasswordField
          label={t("auth.password")}
          value={password}
          onChange={setPassword}
          error={fields.password}
          autoComplete="current-password"
        />
        <div className="-mt-1 text-end">
          <Link to="/forgot-password" className="text-[12.5px] font-medium text-ink-2 hover:text-ink">
            {t("auth.forgot")}
          </Link>
        </div>
        <Button type="submit" variant="primary" busy={busy} className="h-11 text-[15px]">
          {t("auth.signIn")}
        </Button>
      </form>
    </AuthLayout>
  );
}

export function SignupPage() {
  const { t } = useTranslation();
  const next = useNext();
  const finish = useFinish();
  const { busy, error, fields, run } = useForm();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => finish(await auth.signup(email.trim(), password), next));
  };

  return (
    <AuthLayout
      title={t("auth.signUpTitle")}
      subtitle={t("auth.signUpSubtitle")}
      footer={
        <>
          {t("auth.haveAccount")}{" "}
          <Link to={withNext("/login", next)} className={linkCls}>
            {t("auth.signIn")}
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        {error && <Notice tone="error">{error}</Notice>}
        <TextField
          label={t("auth.workEmail")}
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          error={fields.email}
          required
          dir="ltr"
          autoFocus
        />
        <PasswordField
          label={t("auth.password")}
          value={password}
          onChange={setPassword}
          error={fields.password}
          autoComplete="new-password"
          hint={t("auth.passwordRule")}
        />
        <Button type="submit" variant="primary" busy={busy} className="h-11 text-[15px]">
          {t("auth.createAccount")}
        </Button>
        <p className="text-[12px] text-muted">{t("auth.signUpNote")}</p>
      </form>
    </AuthLayout>
  );
}

/** Codes look like ABCD-EFGH; accept them typed in any case, with or without the dash. */
function CodeField({
  value,
  onChange,
  error,
  label,
  numeric = false,
}: {
  value: string;
  onChange: (v: string) => void;
  error?: string;
  label: string;
  numeric?: boolean;
}) {
  return (
    <TextField
      label={label}
      value={value}
      onChange={(e) =>
        onChange(
          numeric
            ? e.target.value.replace(/[^\d]/g, "").slice(0, 6)
            : e.target.value
                .toUpperCase()
                .replace(/[^A-Z0-9-]/g, "")
                .slice(0, 12),
        )
      }
      autoComplete="one-time-code"
      inputMode={numeric ? "numeric" : "text"}
      error={error}
      required
      dir="ltr"
      autoFocus
      className="[&_input]:text-center [&_input]:font-mono [&_input]:text-lg [&_input]:tracking-[0.3em]"
    />
  );
}

/** Pages mid-flow check the server still has that flow pending (a reload, an old tab). */
function usePendingFlow(flow: string, next: string) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let live = true;
    auth.session().then(
      (r) => {
        if (!live) return;
        if (r.authenticated) navigate(next, { replace: true });
        else if (r.pending !== flow) navigate("/login", { replace: true });
        else setReady(true);
      },
      () => live && setReady(true),
    );
    return () => {
      live = false;
    };
  }, [flow, next]);
  return ready;
}

export function VerifyEmailPage() {
  const { t } = useTranslation();
  const next = useNext();
  const finish = useFinish();
  const ready = usePendingFlow("verify_email", next);
  const { busy, error, fields, run, setError } = useForm();
  const [code, setCode] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [resent, setResent] = useState(false);

  useEffect(() => {
    if (cooldown <= 0) return;
    const id = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(id);
  }, [cooldown]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => finish(await auth.verifyEmail(code), next));
  };
  const resend = async () => {
    setCooldown(30);
    setResent(false);
    try {
      await auth.resendVerification();
      setResent(true);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <AuthLayout title={t("auth.verifyTitle")} subtitle={t("auth.verifySubtitle")}>
      {ready && (
        <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
          {error && <Notice tone="error">{error}</Notice>}
          {resent && <Notice tone="success">{t("auth.codeResent")}</Notice>}
          <CodeField label={t("auth.code")} value={code} onChange={setCode} error={fields.key} />
          <Button
            type="submit"
            variant="primary"
            busy={busy}
            disabled={code.replace("-", "").length < 8}
            className="h-11 text-[15px]"
          >
            {t("auth.verify")}
          </Button>
          <Button variant="ghost" size="sm" onClick={resend} disabled={cooldown > 0}>
            {cooldown > 0 ? t("auth.resendIn", { s: cooldown }) : t("auth.resend")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function TwoFactorPage() {
  const { t } = useTranslation();
  const next = useNext();
  const finish = useFinish();
  const ready = usePendingFlow("mfa_authenticate", next);
  const { busy, error, fields, run } = useForm();
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => finish(await auth.twoFactor(code.trim()), next));
  };

  return (
    <AuthLayout
      title={t("auth.twoFactorTitle")}
      subtitle={recovery ? t("auth.recoverySubtitle") : t("auth.twoFactorSubtitle")}
    >
      {ready && (
        <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
          {error && <Notice tone="error">{error}</Notice>}
          {recovery ? (
            <CodeField key="r" label={t("auth.recoveryCode")} value={code} onChange={setCode} error={fields.code} />
          ) : (
            <CodeField key="t" label={t("auth.appCode")} value={code} onChange={setCode} error={fields.code} numeric />
          )}
          <Button type="submit" variant="primary" busy={busy} disabled={code.length < 6} className="h-11 text-[15px]">
            {t("auth.verify")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setRecovery((r) => !r);
              setCode("");
            }}
          >
            {recovery ? t("auth.useApp") : t("auth.useRecovery")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const finish = useFinish();
  const { busy, error, fields, run } = useForm();
  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");

  const request = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const r = await auth.requestReset(email.trim());
      // Same answer whether or not the address has an account.
      if (r.pending === "password_reset_by_code" || r.status === 200) setStep("code");
    });
  };
  const reset = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const r = await auth.resetPassword(code, password);
      if (r.authenticated) await finish(r, "/fleet");
      else navigate("/login?reset=1", { replace: true });
    });
  };

  return (
    <AuthLayout
      title={t("auth.resetTitle")}
      subtitle={step === "email" ? t("auth.resetSubtitle") : t("auth.resetCodeSubtitle", { email: email.trim() })}
      footer={
        <Link to="/login" className={linkCls}>
          {t("auth.backToSignIn")}
        </Link>
      }
    >
      {step === "email" ? (
        <form onSubmit={request} className="flex flex-col gap-3.5" noValidate>
          {error && <Notice tone="error">{error}</Notice>}
          <TextField
            label={t("auth.email")}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            error={fields.email}
            required
            dir="ltr"
            autoFocus
          />
          <Button type="submit" variant="primary" busy={busy} className="h-11 text-[15px]">
            {t("auth.sendCode")}
          </Button>
        </form>
      ) : (
        <form onSubmit={reset} className="flex flex-col gap-3.5" noValidate>
          {error && <Notice tone="error">{error}</Notice>}
          <CodeField label={t("auth.code")} value={code} onChange={setCode} error={fields.key} />
          <PasswordField
            label={t("auth.newPassword")}
            value={password}
            onChange={setPassword}
            error={fields.password}
            autoComplete="new-password"
            hint={t("auth.passwordRule")}
          />
          <Button type="submit" variant="primary" busy={busy} className="h-11 text-[15px]">
            {t("auth.setPassword")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
