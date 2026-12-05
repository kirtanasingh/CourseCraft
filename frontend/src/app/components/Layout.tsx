import { Outlet } from "react-router";
import { Sidebar } from "./Sidebar";
import { Header } from "./Header";
import { ProfilePromptModal } from "./ProfilePromptModal";
import { useTheme } from "../context/ThemeContext";

export function Layout() {
  const T = useTheme();
  return (
    <div
      className="h-screen flex overflow-hidden"
      style={{ background: T.pageBg, transition: "background 200ms" }}
    >
      <Sidebar />
      <div className="flex-1 flex flex-col overflow-hidden">
        <Header />
        <main
          className="flex-1 overflow-hidden"
          style={{ background: T.pageBg, transition: "background 200ms" }}
        >
          <Outlet />
        </main>
      </div>
      <ProfilePromptModal />
    </div>
  );
}
