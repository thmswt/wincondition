import { Navigate, Route, Routes } from "react-router-dom";
import { RequireAdmin } from "./components/RequireAdmin";
import { RequireAuth } from "./components/RequireAuth";
import { Sidebar } from "./components/Sidebar";
import Admin from "./pages/Admin";
import Dashboard from "./pages/Dashboard";
import Matches from "./pages/Matches";
import MatchDetail from "./pages/MatchDetail";
import BrainHome from "./pages/BrainHome";
import Brain from "./pages/Brain";
import ClassGuides from "./pages/ClassGuides";
import ArenaPrinciples from "./pages/ArenaPrinciples";
import CommonMistakes from "./pages/CommonMistakes";
import GuideEdit from "./pages/GuideEdit";
import Comps from "./pages/Comps";
import Drills from "./pages/Drills";
import Settings from "./pages/Settings";
import LandingPage from "./pages/LandingPage";
import LegalStub from "./pages/LegalStub";
import LoginPage from "./pages/LoginPage";
import SignupPage from "./pages/SignupPage";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/privacy" element={<LegalStub title="Privacy Policy" />} />
      <Route path="/terms" element={<LegalStub title="Terms of Service" />} />
      <Route
        path="/*"
        element={
          <RequireAuth>
            <Shell />
          </RequireAuth>
        }
      />
    </Routes>
  );
}

function Shell() {
  return (
    <div
      className="flex h-screen w-full overflow-hidden text-arena-text"
      style={{ background: "var(--arena-shell-gradient)" }}
    >
      <Sidebar />
      <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <Routes>
          <Route path="/app" element={<Dashboard />} />
          <Route path="/matches" element={<Matches />} />
          <Route path="/matches/:id" element={<MatchDetail />}>
            {/* tabs handled inside MatchDetail via :tab param */}
          </Route>
          <Route path="/matches/:id/:tab" element={<MatchDetail />} />
          <Route path="/brain" element={<BrainHome />} />
          <Route path="/brain/matchups" element={<Brain />} />
          <Route path="/brain/matchups/new" element={<GuideEdit />} />
          <Route path="/brain/matchups/:id" element={<GuideEdit />} />
          <Route path="/brain/classes" element={<ClassGuides />} />
          <Route path="/brain/classes/:cls" element={<ClassGuides />} />
          <Route path="/brain/classes/:cls/:spec" element={<ClassGuides />} />
          <Route path="/brain/principles" element={<ArenaPrinciples />} />
          <Route path="/brain/mistakes" element={<CommonMistakes />} />
          <Route path="/comps" element={<Comps />} />
          <Route path="/drills" element={<Drills />} />
          <Route path="/settings" element={<Settings />} />
          <Route
            path="/admin"
            element={
              <RequireAdmin>
                <Admin />
              </RequireAdmin>
            }
          />
          <Route path="*" element={<Navigate to="/app" replace />} />
        </Routes>
      </main>
    </div>
  );
}
