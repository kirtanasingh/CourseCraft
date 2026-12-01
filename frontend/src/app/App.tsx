import { RouterProvider } from "react-router";
import { router } from "./routes";
import { ThemeProvider } from "./context/ThemeContext";
import { AuthProvider } from "./context/AuthContext";
import { BackendStatusBanner } from "./components/BackendStatusBanner";

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BackendStatusBanner />
        <RouterProvider router={router} />
      </AuthProvider>
    </ThemeProvider>
  );
}
