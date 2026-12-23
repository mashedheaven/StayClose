import { useLayoutEffect } from "react";
import { Navigate, Outlet, Route, Routes, useLocation, useNavigationType } from "react-router";
import { AppLayout, Screen } from "./components/Layout";
import { LoadError, Spinner } from "./components/ui";
import { useMe } from "./lib/queries";
import DeletedAccount from "./pages/DeletedAccount";
import DevInbox from "./pages/DevInbox";
import Install from "./pages/Install";
import InviteReady from "./pages/InviteReady";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import NewPerson from "./pages/NewPerson";
import NotFound from "./pages/NotFound";
import People from "./pages/People";
import PersonPage from "./pages/PersonPage";
import Privacy from "./pages/Policies";
import Settings from "./pages/Settings";
import Status from "./pages/Status";
import Today from "./pages/Today";
import Verify from "./pages/Verify";
import Welcome from "./pages/Welcome";

/** A new screen starts at its top; Back returns to where you were. */
function ScrollToTop() {
  const { pathname, search } = useLocation();
  const type = useNavigationType();
  useLayoutEffect(() => {
    if (type !== "POP") window.scrollTo(0, 0);
  }, [pathname, search, type]);
  return null;
}

function RequireAuth() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <Screen glow="meadow"><Spinner /></Screen>;
  // No answer isn't the same as being signed out: offline, say so and stay on this page.
  if (me.data === undefined) return <Screen glow="meadow"><LoadError error={me.error} onRetry={() => void me.refetch()} /></Screen>;
  const here = location.pathname + location.search;
  if (!me.data) return <Navigate to={`/login?next=${encodeURIComponent(here)}`} replace />;
  if (me.data.deletion_scheduled_for) return <DeletedAccount me={me.data} />;
  if (!me.data.onboarded && location.pathname !== "/welcome") {
    return <Navigate to={`/welcome?next=${encodeURIComponent(here)}`} replace />;
  }
  return <Outlet />;
}

export default function App() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/auth/verify" element={<Verify />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/dpo" element={<Privacy />} />
        <Route path="/install" element={<Install />} />
        <Route path="/dev/inbox" element={<DevInbox />} />
        <Route element={<RequireAuth />}>
          <Route path="/welcome" element={<Welcome />} />
          <Route element={<AppLayout />}>
            <Route path="/today" element={<Today />} />
            <Route path="/people" element={<People />} />
            <Route path="/people/new" element={<NewPerson />} />
            <Route path="/people/:id" element={<PersonPage />} />
            <Route path="/people/:id/invite" element={<InviteReady />} />
            <Route path="/status" element={<Status />} />
            <Route path="/settings" element={<Settings />} />
          </Route>
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  );
}
