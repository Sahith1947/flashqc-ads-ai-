import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { ToastProvider } from '../context/ToastContext';
import ErrorBoundary from '../components/ErrorBoundary';
import { AuthProvider, useAuth } from './auth';
import Layout from './Layout';
import { Loading } from './ui';

const Login = lazy(() => import('./pages/Login'));
const AcceptInvite = lazy(() => import('./pages/AcceptInvite'));
const Overview = lazy(() => import('./pages/Overview'));
const Campaigns = lazy(() => import('./pages/Campaigns'));
const CampaignNew = lazy(() => import('./pages/CampaignNew'));
const CampaignDetail = lazy(() => import('./pages/CampaignDetail'));
const Reports = lazy(() => import('./pages/Reports'));
const Connections = lazy(() => import('./pages/Connections'));
const Automation = lazy(() => import('./pages/Automation'));
const Team = lazy(() => import('./pages/Team'));
const Agency = lazy(() => import('./pages/Agency'));
const Create = lazy(() => import('./pages/Create'));
const MetaWizard = lazy(() => import('./pages/MetaWizard'));
const Business = lazy(() => import('./pages/Business'));
const Insights = lazy(() => import('./pages/Insights'));

function Home() {
  const { me } = useAuth();
  if (me.workspaces.length === 1 && !me.is_agency_admin) return <Navigate to={`/w/${me.workspaces[0].id}`} replace />;
  if (me.is_agency_admin) return <Navigate to="/agency" replace />;
  if (me.workspaces.length) return <Navigate to={`/w/${me.workspaces[0].id}`} replace />;
  return (
    <div className="mx-auto max-w-md p-8 text-center">
      <h1 className="text-xl font-semibold">You don't have a workspace yet</h1>
      <p className="mt-2 text-sm text-stone-600">Ask your agency to send you an invite, then open the link in the email.</p>
    </div>
  );
}

function Protected({ children }) {
  const { me, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="p-8"><Loading /></div>;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  return children;
}

export default function FlashApp() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Suspense fallback={<div className="p-8"><Loading /></div>}>
              <Routes>
                <Route path="/login" element={<Login />} />
                <Route path="/accept-invite" element={<AcceptInvite />} />
                <Route path="/" element={<Protected><Home /></Protected>} />
                <Route element={<Protected><Layout /></Protected>}>
                  <Route path="/agency" element={<Agency />} />
                  <Route path="/w/:wsId" element={<Overview />} />
                  <Route path="/w/:wsId/campaigns" element={<Campaigns />} />
                  <Route path="/w/:wsId/create" element={<Create />} />
                  <Route path="/w/:wsId/create/meta" element={<MetaWizard />} />
                  <Route path="/w/:wsId/create/:provider" element={<CampaignNew />} />
                  <Route path="/w/:wsId/campaigns/new" element={<CampaignNew />} />
                  <Route path="/w/:wsId/business" element={<Business />} />
                  <Route path="/w/:wsId/insights" element={<Insights />} />
                  <Route path="/w/:wsId/campaigns/:draftId" element={<CampaignDetail />} />
                  <Route path="/w/:wsId/reports" element={<Reports />} />
                  <Route path="/w/:wsId/connections" element={<Connections />} />
                  <Route path="/w/:wsId/automation" element={<Automation />} />
                  <Route path="/w/:wsId/team" element={<Team />} />
                </Route>
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ErrorBoundary>
  );
}
