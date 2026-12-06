import { useState } from "react";
import { Outlet, useLocation } from "react-router";
import { Sidebar } from "./Sidebar";
import { Header } from "./Header";
import { ProfilePromptModal } from "./ProfilePromptModal";
import { useTheme } from "../context/ThemeContext";

export function Layout() {
  const T = useTheme();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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
          style={{ background: T.pageBg, transition: "background 200ms" }}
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
