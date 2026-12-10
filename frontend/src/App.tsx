import { useEffect } from 'react';
import { BrowserRouter, Navigate, Routes, Route } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import Dashboard from './pages/Dashboard';
import NotFound from './pages/NotFound';
import ReportPage from './pages/ReportPage';
import RequestDetail from './pages/RequestDetail';
import AdminResources from './pages/admin/AdminResources';
import AdminProviders from './pages/admin/AdminProviders';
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
                <Route path="/admin" element={<Navigate to="/admin/resources" replace />} />
                <Route
                    path="/admin/resources"
                    element={
                        <RequireAuth role="admin">
                            <AdminResources />
                        </RequireAuth>
                    }
                />
                <Route
                    path="/admin/providers"
                    element={
                        <RequireAuth role="admin">
                            <AdminProviders />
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
