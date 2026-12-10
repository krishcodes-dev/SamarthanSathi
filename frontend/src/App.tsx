import { BrowserRouter, Navigate, Routes, Route } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import Dashboard from './pages/Dashboard';
import NotFound from './pages/NotFound';
import ReportPage from './pages/ReportPage';
import RequestDetail from './pages/RequestDetail';
import AdminResources from './pages/admin/AdminResources';
import AdminProviders from './pages/admin/AdminProviders';
import DemoBanner from './components/DemoBanner';

export function AppRoutes() {
    return (
        <>
            <DemoBanner />
            <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/report" element={<ReportPage />} />
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/requests/:id" element={<RequestDetail />} />
                <Route path="/admin" element={<Navigate to="/admin/resources" replace />} />
                <Route path="/admin/resources" element={<AdminResources />} />
                <Route path="/admin/providers" element={<AdminProviders />} />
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
