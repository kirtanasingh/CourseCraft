import { useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { Sidebar } from "./Sidebar";
import { Header } from "./Header";
import { ProfilePromptModal } from "./ProfilePromptModal";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";

export function Layout() {
  const T = useTheme();
  const { user, loading } = useAuth();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  if (loading) {
    return (
      <div className="h-screen flex items-center justify-center" style={{ background: T.pageBg, color: T.textSecondary }}>
        Loading session…
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return (
    <div
      className="h-screen flex overflow-hidden"
      style={{ background: T.pageBg, transition: "background 200ms" }}
    >
      <Sidebar
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />
      <div className="flex-1 min-w-0 flex flex-col overflow-hidden">
        <Header onOpenMobileMenu={() => setMobileMenuOpen(true)} />
        <main
          className="flex-1 min-w-0 overflow-hidden"
          style={{ background: T.pageBg, transition: "background 200ms", scrollbarGutter: "stable" }}
        >
          <div key={location.pathname} className="h-full cc-route-enter">
            <Outlet />
          </div>
        </main>
      </div>
      <ProfilePromptModal />
    </div>
  );
}
