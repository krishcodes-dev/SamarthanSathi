import { useEffect } from 'react';
import { BrowserRouter, Navigate, Routes, Route } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import Dashboard from './pages/Dashboard';
import NotFound from './pages/NotFound';
import ReportPage from './pages/ReportPage';
import StatusPage from './pages/StatusPage';
import RequestDetail from './pages/RequestDetail';
import Resources from './pages/Resources';
import ResourceDetail from './pages/ResourceDetail';
import AdminProviders from './pages/admin/AdminProviders';
import AdminAudit from './pages/admin/AdminAudit';
import DemoBanner from './components/DemoBanner';
import LoginPage from './pages/LoginPage';
import RequireAuth from './components/RequireAuth';
import useSession from './store/useSession';

export function AppRoutes() {
    // Once on load: the refresh cookie, if any, becomes a session (the access token is in memory
    // only, so a reload needs it). Public pages render meanwhile.
    const restore = useSession((s) => s.restore);
    useEffect(() => {
        restore();
    }, [restore]);

    return (
        <>
            <DemoBanner />
            <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/report" element={<ReportPage />} />
                <Route path="/status" element={<StatusPage />} />
                <Route path="/status/:code" element={<StatusPage />} />
                <Route path="/login" element={<LoginPage />} />
                <Route
                    path="/dashboard"
                    element={
                        <RequireAuth>
                            <Dashboard />
                        </RequireAuth>
                    }
                />
                <Route
                    path="/requests/:id"
                    element={
                        <RequireAuth>
                            <RequestDetail />
                        </RequireAuth>
                    }
                />
                <Route
                    path="/resources"
                    element={
                        <RequireAuth>
                            <Resources />
                        </RequireAuth>
                    }
                />
                <Route
                    path="/resources/:id"
                    element={
                        <RequireAuth>
                            <ResourceDetail />
                        </RequireAuth>
                    }
                />
                {/* Links from before Phase 7C: the resources screen moved out of /admin. */}
                <Route path="/admin" element={<Navigate to="/resources" replace />} />
                <Route path="/admin/resources" element={<Navigate to="/resources" replace />} />
                <Route
                    path="/admin/providers"
                    element={
                        <RequireAuth role="admin">
                            <AdminProviders />
                        </RequireAuth>
                    }
                />
                <Route
                    path="/admin/audit"
                    element={
                        <RequireAuth role="admin">
                            <AdminAudit />
                        </RequireAuth>
                    }
                />
                <Route path="*" element={<NotFound />} />
            </Routes>
        </>
    );
}

function App() {
    return (
        <BrowserRouter>
            <AppRoutes />
        </BrowserRouter>
    );
}

export default App;
