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
import { DetailedSyllabusStudioScreen } from "./screens/DetailedSyllabusStudioScreen";
import { SignupScreen } from "./screens/SignupScreen";
import { QuickEditScreen } from "./screens/QuickEditScreen";
import { LiveClassScreen } from "./screens/LiveClassScreen";
import { SendForReviewScreen } from "./screens/SendForReviewScreen";
import { MentorDashboardScreen } from "./screens/MentorDashboardScreen";
import { ErrorBoundary, RouteErrorBoundary } from "./components/ErrorBoundary";

function QuestionPaperRoute() {
  return (
    <ErrorBoundary title="Question Paper failed to load">
      <QuestionPaperScreen />
    </ErrorBoundary>
  );
}

function DetailedSyllabusRoute() {
  return (
    <ErrorBoundary title="Detailed Syllabus Studio failed to load">
      <DetailedSyllabusStudioScreen />
    </ErrorBoundary>
  );
}

export const router = createBrowserRouter([
  {
    path: "/",
    Component: HomeScreen,
    errorElement: <RouteErrorBoundary title="Home failed to load" />,
  },
  {
    path: "/login",
    Component: LoginScreen,
    errorElement: <RouteErrorBoundary title="Login failed to load" />,
  },
  {
    path: "/signup",
    Component: SignupScreen,
    errorElement: <RouteErrorBoundary title="Sign-up failed to load" />,
  },
  {
    path: "/",
    Component: Layout,
    errorElement: <RouteErrorBoundary title="CourseCraft failed to load" />,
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
      { path: "analytics",          Component: AnalyticsScreen         },
      { path: "detailed-syllabus",  Component: DetailedSyllabusRoute   },
      { path: "question-paper",     Component: QuestionPaperRoute      },
      { path: "settings",        Component: SettingsScreen         },
      { path: "send-for-review",  Component: SendForReviewScreen   },
      { path: "mentor-dashboard", Component: MentorDashboardScreen },
      { path: "quick-edit",      Component: QuickEditScreen         },
      { path: "live-class",      Component: LiveClassScreen          },
    ],
  },
]);
