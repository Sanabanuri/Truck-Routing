/** Every page of the app. The planner loads first; the rest load when first opened. */
import { lazy, type ReactNode, Suspense, useDeferredValue, useEffect } from "react";
import App from "./App";
import { Spinner } from "./components/ui";
import { navigate, usePath } from "./lib/router";
import { SessionProvider } from "./lib/session";
import { useSession } from "./lib/useSession";

const auth = () => import("./pages/AuthPages");
const LoginPage = lazy(() => auth().then((m) => ({ default: m.LoginPage })));
const SignupPage = lazy(() => auth().then((m) => ({ default: m.SignupPage })));
const VerifyEmailPage = lazy(() => auth().then((m) => ({ default: m.VerifyEmailPage })));
const TwoFactorPage = lazy(() => auth().then((m) => ({ default: m.TwoFactorPage })));
const ForgotPasswordPage = lazy(() => auth().then((m) => ({ default: m.ForgotPasswordPage })));
const AccountPage = lazy(() => import("./pages/AccountPage").then((m) => ({ default: m.AccountPage })));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage").then((m) => ({ default: m.OnboardingPage })));
const InvitePage = lazy(() => import("./pages/InvitePage").then((m) => ({ default: m.InvitePage })));
const TripsPage = lazy(() => import("./pages/fleet/TripsPage").then((m) => ({ default: m.TripsPage })));
const VehiclesPage = lazy(() => import("./pages/fleet/VehiclesPage").then((m) => ({ default: m.VehiclesPage })));
const DriversPage = lazy(() => import("./pages/fleet/DriversPage").then((m) => ({ default: m.DriversPage })));
const RoutesPage = lazy(() => import("./pages/fleet/RoutesPage").then((m) => ({ default: m.RoutesPage })));
const MembersPage = lazy(() => import("./pages/fleet/MembersPage").then((m) => ({ default: m.MembersPage })));
const AlertsPage = lazy(() => import("./pages/fleet/AlertsPage").then((m) => ({ default: m.AlertsPage })));
const DriverPage = lazy(() => import("./pages/DriverPage").then((m) => ({ default: m.DriverPage })));
const SettingsPage = lazy(() => import("./pages/fleet/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const OverviewPage = lazy(() => import("./pages/fleet/OverviewPage").then((m) => ({ default: m.OverviewPage })));
const ActivityPage = lazy(() => import("./pages/fleet/ActivityPage").then((m) => ({ default: m.ActivityPage })));
const ReportsPage = lazy(() => import("./pages/fleet/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const BillingPage = lazy(() => import("./pages/fleet/BillingPage").then((m) => ({ default: m.BillingPage })));
const HelpPage = lazy(() => import("./pages/help/HelpPage").then((m) => ({ default: m.HelpPage })));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage").then((m) => ({ default: m.NotFoundPage })));

const PAGES: Record<string, () => ReactNode> = {
  "/": () => <App />,
  "/login": () => <LoginPage />,
  "/signup": () => <SignupPage />,
  "/verify-email": () => <VerifyEmailPage />,
  "/login/2fa": () => <TwoFactorPage />,
  "/forgot-password": () => <ForgotPasswordPage />,
  "/account": () => <AccountPage />,
  "/onboarding": () => <OnboardingPage />,
  "/invite": () => <InvitePage />,
  "/fleet/overview": () => <OverviewPage />,
  "/fleet/trips": () => <TripsPage />,
  "/fleet/activity": () => <ActivityPage />,
  "/fleet/reports": () => <ReportsPage />,
  "/fleet/billing": () => <BillingPage />,
  "/fleet/vehicles": () => <VehiclesPage />,
  "/fleet/drivers": () => <DriversPage />,
  "/fleet/routes": () => <RoutesPage />,
  "/fleet/members": () => <MembersPage />,
  "/fleet/settings": () => <SettingsPage />,
  "/fleet/alerts": () => <AlertsPage />,
  "/driver": () => <DriverPage />,
  "/help": () => <HelpPage />,
};

function Redirect({ to }: { to: string }) {
  useEffect(() => navigate(to, { replace: true }), [to]);
  return null;
}

/** Dispatchers and owners start on the overview; everyone else on their trips. */
function FleetHome() {
  const { status, can } = useSession();
  if (status === "loading") return null;
  return <Redirect to={can("trips.view_all") ? "/fleet/overview" : "/fleet/trips"} />;
}

function Page() {
  // Deferred: while the next page's code loads, the current page stays on screen
  // instead of flashing the full-screen fallback.
  const raw = useDeferredValue(usePath());
  const path = raw.length > 1 ? raw.replace(/\/+$/, "") : raw;
  if (path === "/fleet") return <FleetHome />;
  const page = PAGES[path];
  return page ? page() : <NotFoundPage />;
}

const loading = (
  <div className="grid min-h-dvh place-items-center bg-paper">
    <Spinner />
  </div>
);

export default function Root() {
  return (
    <SessionProvider>
      <Suspense fallback={loading}>
        <Page />
      </Suspense>
    </SessionProvider>
  );
}
