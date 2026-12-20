import { lazy, Suspense, useEffect, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { LoadingState } from "./components/ui/States";
import { useAuth } from "./stores/auth";
import { HomePage } from "./pages/HomePage";
import { CatalogPage } from "./pages/CatalogPage";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import { NotFoundPage } from "./pages/NotFoundPage";

// Heavier pages are split into separate chunks.
const SongPage = lazy(() => import("./pages/SongPage"));
const EditorPage = lazy(() => import("./pages/EditorPage"));
const PlayerPage = lazy(() => import("./pages/PlayerPage"));
const DictionaryPage = lazy(() => import("./pages/DictionaryPage"));
const AnalysisPage = lazy(() => import("./pages/AnalysisPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const UserPage = lazy(() => import("./pages/UserPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

/** Client-side guard for pages that need an account (the backend enforces it regardless). */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  const location = useLocation();
  if (status === "loading") return <LoadingState />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

export function App() {
  const refresh = useAuth((s) => s.refresh);
  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <AppShell>
      <Suspense fallback={<LoadingState />}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/catalog" element={<CatalogPage />} />
          <Route path="/songs/:songId" element={<SongPage />} />
          <Route path="/player" element={<PlayerPage />} />
          <Route path="/player/:arrangementId" element={<PlayerPage />} />
          <Route path="/chords" element={<DictionaryPage />} />
          <Route path="/chords/:chordName" element={<DictionaryPage />} />
          <Route path="/analysis" element={<RequireAuth><AnalysisPage /></RequireAuth>} />
          <Route path="/editor/new" element={<RequireAuth><EditorPage mode="create" /></RequireAuth>} />
          <Route path="/editor/:arrangementId" element={<RequireAuth><EditorPage mode="edit" /></RequireAuth>} />
          <Route path="/editor/:arrangementId/propose" element={<RequireAuth><EditorPage mode="propose" /></RequireAuth>} />
          <Route path="/profile" element={<RequireAuth><ProfilePage /></RequireAuth>} />
          <Route path="/users/:username" element={<UserPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}
