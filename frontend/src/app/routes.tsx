import { createBrowserRouter } from "react-router";
import { Layout } from "./components/Layout";
import { LoginScreen } from "./screens/LoginScreen";
import { HomeScreen } from "./screens/HomeScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { CourseDetailScreen } from "./screens/CourseDetailScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import { UploadScreen } from "./screens/UploadScreen";
import { ProcessingScreen } from "./screens/ProcessingScreen";
import { AgentsScreen } from "./screens/AgentsScreen";
import { EvaluatorScreen } from "./screens/EvaluatorScreen";
import { ReviewScreen } from "./screens/ReviewScreen";
import { AssemblyScreen } from "./screens/AssemblyScreen";
import { OutputScreen } from "./screens/OutputScreen";
import { AnalyticsScreen } from "./screens/AnalyticsScreen";
import { QuestionPaperScreen } from "./screens/QuestionPaperScreen";
import { SignupScreen } from "./screens/SignupScreen";
import { ErrorBoundary } from "./components/ErrorBoundary";

function QuestionPaperRoute() {
  return (
    <ErrorBoundary title="Question Paper failed to load">
      <QuestionPaperScreen />
    </ErrorBoundary>
  );
}

export const router = createBrowserRouter([
  {
    path: "/",
    Component: HomeScreen,
  },
  {
    path: "/login",
    Component: LoginScreen,
  },
  {
    path: "/signup",
    Component: SignupScreen,
  },
  {
    path: "/",
    Component: Layout,
    children: [
      { path: "dashboard",       Component: DashboardScreen       },
      { path: "course/:id",      Component: CourseDetailScreen    },
      { path: "upload",          Component: UploadScreen          },
      { path: "processing",      Component: ProcessingScreen       },
      { path: "agents",          Component: AgentsScreen           },
      { path: "evaluator",       Component: EvaluatorScreen        },
      { path: "review",          Component: ReviewScreen           },
      { path: "assembly",        Component: AssemblyScreen         },
      { path: "output",          Component: OutputScreen           },
      { path: "analytics",       Component: AnalyticsScreen        },
      { path: "question-paper",  Component: QuestionPaperRoute     },
      { path: "settings",        Component: SettingsScreen         },
    ],
  },
]);
