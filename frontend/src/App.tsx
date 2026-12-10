import { BrowserRouter, Routes, Route } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import Dashboard from './pages/Dashboard';
import NotFound from './pages/NotFound';
import ReportPage from './pages/ReportPage';
import RequestDetail from './pages/RequestDetail';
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
