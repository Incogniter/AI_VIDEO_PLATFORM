import { lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { APP_ROUTES } from './constants/app'
import RequireAuth from './auth/RequireAuth'
import AppShell from './components/AppShell/AppShell'
import JobPilotPage from "./pages/JobPilot/JobPilotPage";

const DiscoverPage = lazy(() => import('./pages/DiscoverPage/DiscoverPage'))
const ExplorePage = lazy(() => import('./pages/ExplorePage/ExplorePage'))
const UploadPage = lazy(() => import('./pages/UploadPage/UploadPage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage/ProfilePage'))
const MobileVerifyPage = lazy(() => import('./pages/MobileVerifyPage/MobileVerifyPage'))
const WatchPage = lazy(() => import("./pages/WatchPage/WatchPage"));
const InboxPage = lazy(() => import("./pages/InboxPage/InboxPage"));
import RequireRole from "./auth/RequireRole";
const LiveStudioPage = lazy(
  () => import("./pages/LiveStreaming/LiveStudioPage"),
);

const LiveWatchPage = lazy(() => import("./pages/LiveStreaming/LiveWatchPage"));

export default function App() {
  return (
    <Routes>
      <Route
        path={APP_ROUTES.mobileVerify.slice(1)}
        element={<MobileVerifyPage />}
      />
      <Route element={<AppShell />}>
        <Route index element={<DiscoverPage />} />
        <Route path={APP_ROUTES.explore.slice(1)} element={<ExplorePage />} />
        <Route path={APP_ROUTES.upload.slice(1)} element={<UploadPage />} />
        <Route
          path={APP_ROUTES.inbox.slice(1)}
          element={
            <RequireAuth>
              <InboxPage />
            </RequireAuth>
          }
        />
        <Route path="users/:userId" element={<ProfilePage />} />
        <Route path={APP_ROUTES.profile.slice(1)} element={<ProfilePage />} />
        <Route path="watch/:videoId" element={<WatchPage />} />
        <Route path="*" element={<Navigate to={APP_ROUTES.home} replace />} />
        <Route
          path="jobpilot/*"
          element={
            <RequireRole roles={["admin", "super_admin"]}>
              <JobPilotPage />
            </RequireRole>
          }
        />
        <Route
          path="live/studio"
          element={
            <RequireAuth>
              <LiveStudioPage />
            </RequireAuth>
          }
        />

        <Route path="live/unlisted/:shareToken" element={<LiveWatchPage />} />

        <Route path="live/:streamId" element={<LiveWatchPage />} />
      </Route>
    </Routes>
  );
}
