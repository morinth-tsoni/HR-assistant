import Automation from "./pages/Automation";
import DirectionEmployees from "./pages/DirectionEmployees";
import Employees from "./pages/Employees";
import { lazy, Suspense, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, createMemoryRouter, Navigate, Outlet, useParams, useSearchParams } from "react-router";
import { RouterProvider } from "react-router/dom";
import { ApiError } from "./api";
import "./app/i18n";
import { SessionProvider } from "./app/session";
import Shell from "./app/Shell";
import Login from "./pages/Login";
import { Dashboard, DirectionPage, NotFound, SurveyList } from "./pages/Workspace";
import { Cases, CaseDetail, CaseFormPage } from "./pages/Cases";
import { NamedResponsePage } from "./pages/Responses";
import Settings from "./pages/Settings";
import { Actions, ActionDetail, NewAction } from "./pages/Actions";
import { directions } from "./features/surveys/directions";
import PublicSurvey from "./PublicSurvey";
import { Loading } from "./shared/ui/States";

const NewSurvey = lazy(() => import("./pages/Surveys").then((module) => ({ default: module.NewSurvey })));
const SurveyPage = lazy(() => import("./pages/Surveys").then((module) => ({ default: module.SurveyPage })));

function EmployeeRoute() { const { token } = useParams(); return <PublicSurvey key={token} token={token!} />; }
function PersonalInvite() { const { token } = useParams(); return <PublicSurvey key={token} token={token!} personal />; }
function SurveyRoute() { const { id, tab } = useParams(); return tab ? <Suspense fallback={<Loading />}><SurveyPage key={id} /></Suspense> : <Navigate to={`/surveys/${id}/overview`} replace />; }
function CaseFormRoute() { const { id } = useParams(); const [params] = useSearchParams(); return <CaseFormPage key={id ?? `new:${params.get("scenario") ?? "onboarding"}`} />; }
function ActionRoute() { const { id } = useParams(); const [params] = useSearchParams(); return id ? <ActionDetail key={id} /> : <NewAction key={params.toString()} />; }
export function createAppRouter(entries?: string[]) {
  const routes = [
    { path: "/s/:token", element: <EmployeeRoute /> }, { path: "/i/:token", element: <PersonalInvite /> },
    { element: <SessionProvider><Outlet /></SessionProvider>, children: [
      { path: "/login", element: <Login /> },
      { element: <Shell />, errorElement: <NotFound />, children: [
        { path: "/employees", element: <Employees /> }, { path: "/automation", element: <Automation /> }, { path: "/", element: <Dashboard /> }, { path: "/surveys", element: <SurveyList /> },
        ...directions.flatMap((direction) => [
          { path: direction.path, element: <DirectionPage direction={direction} /> },
          { path: `${direction.path}/employees`, element: <DirectionEmployees direction={direction} /> },
          { path: `${direction.path}/surveys`, element: <SurveyList direction={direction} /> },
          ...(direction.scenario !== "pulse" ? [{ path: `${direction.path}/cases`, element: <Cases direction={direction} /> }] : []),
        ]),
        { path: "/surveys/new", element: <Suspense fallback={<Loading />}><NewSurvey /></Suspense> }, { path: "/surveys/:id/:tab?", element: <SurveyRoute /> },
        { path: "/cases/new", element: <CaseFormRoute /> }, { path: "/cases/:id/edit", element: <CaseFormRoute /> }, { path: "/cases/:id", element: <CaseDetail /> }, { path: "/surveys/:id/responses/:responseId", element: <NamedResponsePage /> }, { path: "/actions", element: <Actions /> }, { path: "/actions/new", element: <ActionRoute /> }, { path: "/actions/:id", element: <ActionRoute /> },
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