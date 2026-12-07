import { type ReactNode } from "react";
import { createBrowserRouter, Navigate } from "react-router";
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
import { AssignmentGeneratorScreen } from "./screens/AssignmentGeneratorScreen";
import { SignupScreen } from "./screens/SignupScreen";
import { QuickEditScreen } from "./screens/QuickEditScreen";
import { LiveClassScreen } from "./screens/LiveClassScreen";
import { SendForReviewScreen } from "./screens/SendForReviewScreen";
import { MentorDashboardScreen } from "./screens/MentorDashboardScreen";
import { MentorOverviewScreen } from "./screens/MentorOverviewScreen";
import { MentorQueueScreen } from "./screens/MentorQueueScreen";
import { MentorClustersScreen } from "./screens/MentorClustersScreen";
import { MentorInsightsScreen } from "./screens/MentorInsightsScreen";
import { MentorHistoryScreen } from "./screens/MentorHistoryScreen";
import { ErrorBoundary, RouteErrorBoundary } from "./components/ErrorBoundary";
import { useAuth } from "./context/AuthContext";

function FacultyOnlyRoute({ children }: { children: ReactNode }) {
  const { loading, isMentorOnly } = useAuth();
  if (!loading && isMentorOnly) {
    return <Navigate to="/mentor/overview" replace />;
  }
  return <>{children}</>;
}

function MentorOnlyRoute({ children }: { children: ReactNode }) {
  const { loading, hasMentorRole, user } = useAuth();
  if (!loading && user && !hasMentorRole) {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
}

function QuestionPaperRoute() {
  return (
    <FacultyOnlyRoute>
      <ErrorBoundary title="Question Paper failed to load">
        <QuestionPaperScreen />
      </ErrorBoundary>
    </FacultyOnlyRoute>
  );
}

function DetailedSyllabusRoute() {
  return (
    <FacultyOnlyRoute>
      <ErrorBoundary title="Detailed Syllabus Studio failed to load">
        <DetailedSyllabusStudioScreen />
      </ErrorBoundary>
    </FacultyOnlyRoute>
  );
}

function AssignmentGeneratorRoute() {
  return (
    <FacultyOnlyRoute>
      <ErrorBoundary title="Assignment Generator failed to load">
        <AssignmentGeneratorScreen />
      </ErrorBoundary>
    </FacultyOnlyRoute>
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
      { path: "dashboard",         element: <FacultyOnlyRoute><DashboardScreen /></FacultyOnlyRoute> },
      { path: "course/:id",        element: <FacultyOnlyRoute><CourseDetailScreen /></FacultyOnlyRoute> },
      { path: "upload",            element: <FacultyOnlyRoute><UploadScreen /></FacultyOnlyRoute> },
      { path: "processing",        element: <FacultyOnlyRoute><ProcessingScreen /></FacultyOnlyRoute> },
      { path: "agents",            element: <FacultyOnlyRoute><AgentsScreen /></FacultyOnlyRoute> },
      { path: "evaluator",         element: <FacultyOnlyRoute><EvaluatorScreen /></FacultyOnlyRoute> },
      { path: "review",            element: <FacultyOnlyRoute><ReviewScreen /></FacultyOnlyRoute> },
      { path: "assembly",          element: <FacultyOnlyRoute><AssemblyScreen /></FacultyOnlyRoute> },
      { path: "output",            element: <FacultyOnlyRoute><OutputScreen /></FacultyOnlyRoute> },
      { path: "analytics",         element: <FacultyOnlyRoute><AnalyticsScreen /></FacultyOnlyRoute> },
      { path: "detailed-syllabus", Component: DetailedSyllabusRoute },
      { path: "question-paper",    Component: QuestionPaperRoute },
      { path: "assignments",       Component: AssignmentGeneratorRoute },
      { path: "send-for-review",   element: <FacultyOnlyRoute><SendForReviewScreen /></FacultyOnlyRoute> },
      { path: "clusters/manage",   element: <MentorOnlyRoute><MentorClustersScreen manageOnly /></MentorOnlyRoute> },
      { path: "quick-edit",        element: <FacultyOnlyRoute><QuickEditScreen /></FacultyOnlyRoute> },
      { path: "live-class",        element: <FacultyOnlyRoute><LiveClassScreen /></FacultyOnlyRoute> },

      // Dedicated Cluster Mentor Portal Routes
      { path: "mentor",                       element: <MentorOnlyRoute><Navigate to="/mentor/overview" replace /></MentorOnlyRoute> },
      { path: "mentor/overview",              element: <MentorOnlyRoute><MentorOverviewScreen /></MentorOnlyRoute> },
      { path: "mentor/queue",                 element: <MentorOnlyRoute><MentorQueueScreen /></MentorOnlyRoute> },
      { path: "mentor/clusters",              element: <MentorOnlyRoute><MentorClustersScreen /></MentorOnlyRoute> },
      { path: "mentor/insights",              element: <MentorOnlyRoute><MentorInsightsScreen /></MentorOnlyRoute> },
      { path: "mentor/history",               element: <MentorOnlyRoute><MentorHistoryScreen /></MentorOnlyRoute> },
      { path: "mentor/review",                element: <MentorOnlyRoute><MentorDashboardScreen /></MentorOnlyRoute> },
      { path: "mentor/review/:submissionId",  element: <MentorOnlyRoute><MentorDashboardScreen /></MentorOnlyRoute> },
      { path: "mentor-dashboard",             element: <MentorOnlyRoute><MentorDashboardScreen /></MentorOnlyRoute> },

      { path: "settings",          Component: SettingsScreen },
    ],
  },
]);
