import { lazy, Suspense, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, createMemoryRouter, Navigate, Outlet, useParams } from "react-router";
import { RouterProvider } from "react-router/dom";
import { ApiError } from "./api";
import "./app/i18n";
import { SessionProvider } from "./app/session";
import Shell from "./app/Shell";
import Login from "./pages/Login";
import { Actions, CaseDetail, Cases, Dashboard, DirectionPage, NotFound, SurveyList } from "./pages/Workspace";
import Settings from "./pages/Settings";
import { directions } from "./features/surveys/directions";
import PublicSurvey from "./PublicSurvey";
import { Empty, Loading } from "./shared/ui/States";
import { useTranslation } from "react-i18next";

const NewSurvey = lazy(() => import("./pages/Surveys").then((module) => ({ default: module.NewSurvey })));
const SurveyPage = lazy(() => import("./pages/Surveys").then((module) => ({ default: module.SurveyPage })));

function EmployeeRoute() { const { token } = useParams(); return <PublicSurvey key={token} token={token!} />; }
function PersonalInvite() { const { t } = useTranslation(); return <main className="content public-content"><Empty title={t("unavailableCollection")} description={t("blockedCollectionCopy")} /></main>; }
function SurveyRoute() { const { id, tab } = useParams(); return tab ? <Suspense fallback={<Loading />}><SurveyPage key={id} /></Suspense> : <Navigate to={`/surveys/${id}/overview`} replace />; }
export function createAppRouter(entries?: string[]) {
  const routes = [
    { path: "/s/:token", element: <EmployeeRoute /> }, { path: "/i/:token", element: <PersonalInvite /> },
    { element: <SessionProvider><Outlet /></SessionProvider>, children: [
      { path: "/login", element: <Login /> },
      { element: <Shell />, errorElement: <NotFound />, children: [
        { path: "/", element: <Dashboard /> }, { path: "/surveys", element: <SurveyList /> },
        ...directions.flatMap((direction) => [{ path: direction.path, element: <DirectionPage direction={direction} /> }, { path: `${direction.path}/surveys`, element: <SurveyList direction={direction} /> }, ...(direction.scenario !== "pulse" ? [{ path: `${direction.path}/cases`, element: <Cases direction={direction} /> }] : [])]),
        { path: "/surveys/new", element: <Suspense fallback={<Loading />}><NewSurvey /></Suspense> }, { path: "/surveys/:id/:tab?", element: <SurveyRoute /> },
        { path: "/cases/:id", element: <CaseDetail /> }, { path: "/actions", element: <Actions /> },
        { path: "/settings", element: <Navigate to="/settings/company" replace /> }, { path: "/settings/:tab", element: <Settings /> },
        { path: "*", element: <NotFound /> },
      ] },
    ] },
  ];
  return entries ? createMemoryRouter(routes, { initialEntries: entries }) : createBrowserRouter(routes);
}
export function createQueryClient() { return new QueryClient({ defaultOptions: { queries: { staleTime: 20_000, retry: (attempt, error) => attempt < 1 && (!(error instanceof ApiError) || error.status >= 500), refetchOnWindowFocus: false }, mutations: { retry: false } } }); }
export default function App({ initialEntries, router: suppliedRouter }: { initialEntries?: string[]; router?: ReturnType<typeof createAppRouter> }) {
  const [client] = useState(createQueryClient); const [router] = useState(() => suppliedRouter ?? createAppRouter(initialEntries));
  return <QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>;
}
