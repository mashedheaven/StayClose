import { Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { AppLayout } from "./components/Layout";
import { Spinner } from "./components/ui";
import { useMe } from "./lib/queries";
import DeletedAccount from "./pages/DeletedAccount";
import DevInbox from "./pages/DevInbox";
import Install from "./pages/Install";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import NewPerson from "./pages/NewPerson";
import NotFound from "./pages/NotFound";
import People from "./pages/People";
import PersonPage from "./pages/PersonPage";
import { Dpo, Privacy } from "./pages/Policies";
import Settings from "./pages/Settings";
import Status from "./pages/Status";
import Today from "./pages/Today";
import Verify from "./pages/Verify";
import Welcome from "./pages/Welcome";

function RequireAuth() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <Spinner />;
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
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/auth/verify" element={<Verify />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/dpo" element={<Dpo />} />
      <Route path="/install" element={<Install />} />
      <Route path="/dev/inbox" element={<DevInbox />} />
      <Route element={<RequireAuth />}>
        <Route path="/welcome" element={<Welcome />} />
        <Route element={<AppLayout />}>
          <Route path="/today" element={<Today />} />
          <Route path="/people" element={<People />} />
          <Route path="/people/new" element={<NewPerson />} />
          <Route path="/people/:id" element={<PersonPage />} />
          <Route path="/status" element={<Status />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
